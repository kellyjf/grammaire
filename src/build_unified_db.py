"""Merge the per-book databases into one grammar database: data/grammar.db (schema.sql, v3)

Usage: python3 src/build_unified_db.py

1. sources    every book database is copied in (pages, outline, passages, examples, references, index), keeping
              the positions that open the PDF at the right place; ids are new, book_topic_id keeps the old one.
2. concepts   the four hierarchies of src/taxonomy.py (parts of speech, verb categories, syntactic units, syntactic
              functions), with their curated definitions, examples (and the word they illustrate) and the
              'realized_by' links from functions to the classes and units that fill them.
3. alignment  each book section is aligned with the concepts its title names (relation 'same' when the title is the
              concept, 'narrower' when it names an aspect of it, 'defines' for a 'Définition' / 'Généralités' section
              under an aligned section), and each index entry that names a concept adds 'mentions' for its pages.
              Each book's own wording of an aligned title becomes a concept label of that book.
4. evidence   per concept and book: the definition passage of the aligned section, the book's examples in it,
              and passages worded as rules (agreement, spelling, word order, construction, usage), as draft rules.
"""
import sys, os, re, sqlite3, collections, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import taxonomy as T

ROOT = C.ROOT


# ------------------------------------------------------------------ text normalisation for matching
def singular(w):
    if len(w) > 4 and w.endswith("aux") and w not in ("faux",):
        return w[:-3] + "al"
    if len(w) > 3 and w[-1] in "sx" and not w.endswith(("ss", "is", "us")) and w not in ("temps", "voix", "corps", "fois", "pas", "plus", "moins", "sans", "dans", "sous", "vers", "apres", "tres", "mais", "puis", "toujours", "jamais"):
        return w[:-1]
    return w


def norm(s):
    s = C.fold(s)
    s = re.sub(r"^\s*(partie|chapitre|annexe)\s+[\divxl]+\s*", "", s)
    s = re.sub(r"^\s*[\d.]+\s*", "", s)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"^(l'|le |la |les |un |une |des |du |d')", "", s.strip())
    s = s.replace("l'", "").replace("d'", "d' ").replace("-", " ")
    words = [singular(w) for w in re.findall(r"[a-z0-9']+", s)]
    return " ".join(words).replace("d' ", "d'").strip()


SAFE_SINGLE = {"nom", "determinant", "adjectif", "pronom", "verbe", "adverbe", "preposition", "conjonction", "interjection", "article",
               "participe", "infinitif", "subjonctif", "indicatif", "imperatif", "conditionnel", "gerondif", "imparfait", "apposition",
               "epithete", "apostrophe", "sujet", "predicat", "attribut", "relative", "completive", "auxiliaire", "passif", "conjugaison",
               "circonstancielle", "incise", "presentatif", "factitif", "pronominal", "impersonnel"}


def find_terms(title_n, term_index):
    """Maximal, non-overlapping concept terms found in a normalised title: [(start, end, slug, term)]."""
    hits = []
    padded = f" {title_n} "
    for term, slugs in term_index.items():
        if " " not in term and term not in SAFE_SINGLE and term != title_n:
            continue
        for m in re.finditer(re.escape(f" {term} "), padded):
            for slug in slugs:
                hits.append((m.start(), m.start() + len(term), slug, term))
    hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))
    kept = []
    for h in hits:
        if any(not (h[1] <= k[0] or h[0] >= k[1]) for k in kept if (k[1] - k[0]) > (h[1] - h[0])):
            continue
        if any(k[0] == h[0] and k[1] == h[1] and k[2] != h[2] for k in kept):
            # same span claimed by two concepts: keep both (e.g. a term shared on purpose)
            pass
        kept.append(h)
    return kept


# ------------------------------------------------------------------ 1. sources
def copy_book(db, code):
    path = C.book_db(code)
    if not os.path.exists(path):
        print(f"  ! {path} missing: run src/build_book_db.py {code}")
        return None
    b = sqlite3.connect(path)
    bk = b.execute("select code,title,short_title,author,publisher,year,source_kind,audience,layout,pdf_filename,output_pdf,pdf_pages,text_origin,outline_origin,printed_page_rule from book").fetchone()
    sid = db.execute("""insert into sources(code,title,short_title,author,publisher,year,source_kind,audience,layout,pdf_filename,output_pdf,pdf_pages,text_origin,
                        outline_origin,printed_page_rule,book_db,language) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'fr')""",
                     (*bk, os.path.relpath(path, ROOT))).lastrowid
    pmap, tmap, psmap = {}, {}, {}
    for r in b.execute("select id,seq,pdf_page,pdf_half,printed_page,x0,y0,x1,y1,text_source,text_quality,text_raw,running_header,is_body from pages order by seq"):
        q = "clean" if r[9] == "native" else ("ocr" if (r[10] or 0) >= 0.9 else "ocr_noisy")
        if not r[11].strip():
            q = "none"
        pmap[r[0]] = db.execute("""insert into pages(source_id,pdf_page,pdf_half,printed_page,running_header,is_body,text_quality,text_raw,seq,x0,y0,x1,y1,text_source)
                                   values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (sid, r[2], r[3], r[4], r[12], r[13], q, r[11], r[1], r[5], r[6], r[7], r[8], r[9])).lastrowid
    for r in b.execute("select id,parent_id,seq,depth,topic_type,number_label,title,path,printed_page,start_page_id,end_page_id,pdf_page,pdf_half,y,end_pdf_page,end_y,located from topics order by seq"):
        tmap[r[0]] = db.execute("""insert into topics(source_id,parent_id,seq,depth,topic_type,number_label,title,start_page_id,end_page_id,path,printed_page,pdf_page,pdf_half,y,
                                   end_pdf_page,end_y,located,book_topic_id) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                (sid, tmap.get(r[1]), r[2], r[3], r[4], r[5], r[6], pmap.get(r[9]), pmap.get(r[10]), r[7], r[8], r[11], r[12], r[13], r[14], r[15], r[16], r[0])).lastrowid
    for r in b.execute("select id,topic_id,page_id,seq,kind,label,text,y0,y1 from passages where topic_id is not null order by seq"):
        psmap[r[0]] = db.execute("insert into passages(topic_id,page_id,seq,kind,label,text,y0,y1) values (?,?,?,?,?,?,?,?)",
                                 (tmap[r[1]], pmap[r[2]], r[3], r[4], r[5], r[6], r[7], r[8])).lastrowid
    cites = {}
    for r in b.execute("select passage_id,topic_id,page_id,text,citation,y from examples"):
        cid = None
        if r[4]:
            cid = cites.get(r[4]) or db.execute("insert into citations(raw) values (?)", (r[4],)).lastrowid
            cites[r[4]] = cid
        db.execute("insert into examples(passage_id,text,citation_id,origin,source_id,topic_id,page_id,y) values (?,?,?, 'extracted',?,?,?,?)",
                   (psmap.get(r[0]), r[3], cid, sid, tmap.get(r[1]), pmap.get(r[2]), r[5]))
    for r in b.execute("select from_page_id,from_topic_id,raw_text,ref_kind,x0,y0,x1,y1,to_topic_id,to_page_id,to_y,resolved from source_refs"):
        db.execute("""insert into source_refs(from_page_id,from_topic_id,raw_text,ref_kind,x0,y0,x1,y1,to_topic_id,to_page_id,to_y,resolved)
                      values (?,?,?,?,?,?,?,?,?,?,?,?)""", (pmap[r[0]], tmap.get(r[1]), r[2], r[3], r[4], r[5], r[6], r[7], tmap.get(r[8]), pmap.get(r[9]), r[10], r[11]))
    imap = {}
    for r in b.execute("select id,parent_id,term,raw,page_id from index_entries order by id"):
        imap[r[0]] = db.execute("insert into index_entries(source_id,parent_id,term,raw,page_id) values (?,?,?,?,?)", (sid, imap.get(r[1]), r[2], r[3], pmap.get(r[4]))).lastrowid
    for r in b.execute("select entry_id,printed_page,page_id,topic_id from index_locations"):
        db.execute("insert into index_locations(entry_id,printed_page,page_id,topic_id) values (?,?,?,?)", (imap[r[0]], r[1], pmap.get(r[2]), tmap.get(r[3])))
    return sid


# ------------------------------------------------------------------ 2. concepts
def load_concepts(db):
    slug_id = {}
    kinds = {"pos": "word_class", "verbcat": "mood_tense", "unit": "unit", "function": "function"}
    for k, (name, en, desc) in T.TREES.items():
        slug_id[k] = db.execute("insert into concepts(parent_id,slug,name,kind,description,tree,name_en,ord,depth,path,origin) values (null,?,?,?,?,?,?,?,0,?, 'curated')",
                                (k, name, kinds[k], desc, k, en, list(T.TREES).index(k), name)).lastrowid
    tree_of = {k: k for k in T.TREES}
    order = collections.Counter()
    paths = {k: T.TREES[k][0] for k in T.TREES}
    depth = {k: 0 for k in T.TREES}
    for c in T.CONCEPTS:
        p = c["parent"]
        tree_of[c["slug"]] = tree_of[p]
        depth[c["slug"]] = depth[p] + 1
        paths[c["slug"]] = paths[p] + " > " + c["name"]
        order[p] += 1
        slug_id[c["slug"]] = db.execute("""insert into concepts(parent_id,slug,name,kind,description,tree,name_en,ord,depth,path,origin)
                                           values (?,?,?,?,?,?,?,?,?,?, 'curated')""",
                                        (slug_id[p], c["slug"], c["name"], c["kind"], c["definition"], tree_of[c["slug"]], c["en"], order[p], depth[c["slug"]], paths[c["slug"]])).lastrowid
        cid = slug_id[c["slug"]]
        db.execute("insert into concept_labels(concept_id,label,source_id,label_type) values (?,?,null,'preferred')", (cid, c["name"]))
        db.execute("insert or ignore into concept_labels(concept_id,label,source_id,label_type) values (?,?,null,'alternative')", (cid, c["en"]))
        for t in c["terms"]:
            db.execute("insert or ignore into concept_labels(concept_id,label,source_id,label_type) values (?,?,null,'alternative')", (cid, t))
        db.execute("insert into concept_definitions(concept_id,text,origin) values (?,?, 'curated')", (cid, c["definition"]))
        for k, (sent, target) in enumerate(c["examples"]):
            eid = db.execute("insert into examples(text,origin) values (?, 'curated')", (sent,)).lastrowid
            parts = [p.strip() for p in target.split("…")]
            pos = 0
            for part in parts:
                i = sent.find(part, pos)
                if i >= 0:
                    db.execute("insert into example_spans(example_id,start_char,end_char,role,concept_id) values (?,?,?, 'target', ?)", (eid, i, i + len(part), cid))
                    pos = i + len(part)
            db.execute("insert into concept_examples(concept_id,example_id,ord) values (?,?,?)", (cid, eid, k))
    for c in T.CONCEPTS:
        for r in c["realized_by"]:
            db.execute("insert or ignore into concept_relations(from_concept_id,to_concept_id,relation) values (?,?, 'realized_by')", (slug_id[c["slug"]], slug_id[r]))
        for r, rel in c["related"]:
            db.execute("insert or ignore into concept_relations(from_concept_id,to_concept_id,relation) values (?,?,?)", (slug_id[c["slug"]], slug_id[r], rel))
    return slug_id


# ------------------------------------------------------------------ 3. alignment
def align(db, slug_id):
    term_index = collections.defaultdict(set)
    for c in T.CONCEPTS:
        for t in [c["name"]] + c["terms"]:
            n = norm(t)
            if n:
                term_index[n].add(c["slug"])
    n_rel = collections.Counter()
    topics = db.execute("select id, source_id, parent_id, title, topic_type from topics order by source_id, seq").fetchall()
    concept_of = collections.defaultdict(list)          # topic -> [(slug, relation)]
    for tid, sid, parent, title, ttype in topics:
        tn = norm(title)
        if not tn or ttype in ("front_matter",):
            continue
        if tn in T.GENERIC_TITLES or C.fold(title) in T.GENERIC_TITLES:
            for slug, rel in concept_of.get(parent, []):
                if rel == "same":
                    concept_of[tid].append((slug, "defines"))
            continue
        for s, e, slug, term in find_terms(tn, term_index):
            rel = "same" if term == tn else "narrower"
            concept_of[tid].append((slug, rel))
    for tid, lst in concept_of.items():
        sid, title = db.execute("select source_id, title from topics where id=?", (tid,)).fetchone()
        for slug, rel in lst:
            score = {"same": 1.0, "defines": 0.9, "narrower": 0.7}[rel]
            db.execute("insert or ignore into topic_concepts(topic_id,concept_id,relation,status,score,method) values (?,?,?, 'proposed',?,?)",
                       (tid, slug_id[slug], rel, score, "parent" if rel == "defines" else "title"))
            n_rel[rel] += 1
            if rel == "same":
                db.execute("insert or ignore into concept_labels(concept_id,label,source_id,label_type) values (?,?,?, 'source_term')",
                           (slug_id[slug], re.sub(r"^\s*[\d.]+\s*", "", title), sid))
    # index entries naming a concept: the pages they point to mention it
    for eid, sid, term, parent_term in db.execute("""select e.id, e.source_id, e.term, p.term from index_entries e left join index_entries p on p.id=e.parent_id""").fetchall():
        cands = [norm(term)] + ([norm(parent_term + " " + term), norm(term + " " + parent_term)] if parent_term else [])
        slugs = set()
        for cnd in cands:
            slugs |= term_index.get(cnd, set())
        if not slugs:
            continue
        for slug in slugs:
            db.execute("insert or ignore into concept_labels(concept_id,label,source_id,label_type) values (?,?,?, 'source_term')", (slug_id[slug], term, sid))
            for (topic_id,) in db.execute("select topic_id from index_locations where entry_id=? and topic_id is not null", (eid,)).fetchall():
                cur = db.execute("insert or ignore into topic_concepts(topic_id,concept_id,relation,status,score,method) values (?,?, 'mentions','proposed',0.4,'index')",
                                 (topic_id, slug_id[slug]))
                n_rel["mentions"] += cur.rowcount
    return n_rel


# ------------------------------------------------------------------ 4. evidence
def evidence(db, slug_id):
    n_def = n_ex = n_rule = 0
    for slug, cid in slug_id.items():
        if slug in T.TREES:
            continue
        for (sid,) in db.execute("select id from sources").fetchall():
            # a) the book's definition: first definition passage of a 'defines' section, else of the 'same' section
            rows = db.execute("""select tc.topic_id, tc.relation from topic_concepts tc join topics t on t.id=tc.topic_id
                                 where tc.concept_id=? and t.source_id=? and tc.relation in ('defines','same') order by tc.relation='defines' desc, t.seq""", (cid, sid)).fetchall()
            done = False
            for tid, rel in rows:
                ps = db.execute("""select id, kind, text, page_id, y0 from passages where topic_id=? and kind not in ('heading','example_block')
                                   and length(text) between 60 and 1500 order by seq limit 6""", (tid,)).fetchall()
                pick = next((p for p in ps if p[1] == "definition"), None) or next((p for p in ps if p[1] == "explanation"), None)
                if pick:
                    db.execute("insert into concept_definitions(concept_id,text,origin,source_id,topic_id,passage_id,page_id,y) values (?,?, 'extracted',?,?,?,?,?)",
                               (cid, pick[2][:900], sid, tid, pick[0], pick[3], pick[4]))
                    n_def += 1; done = True
                    break
            # b) the book's examples in sections aligned with the concept
            ex = db.execute("""select e.id from examples e join topic_concepts tc on tc.topic_id=e.topic_id
                               where tc.concept_id=? and e.source_id=? and tc.relation in ('same','defines','narrower') and length(e.text) < 220
                               order by tc.relation='narrower', e.id limit 12""", (cid, sid)).fetchall()
            for k, (eid,) in enumerate(ex):
                db.execute("insert or ignore into concept_examples(concept_id,example_id,ord) values (?,?,?)", (cid, eid, 100 + k)); n_ex += 1
            # c) passages worded as rules
            ps = db.execute("""select p.id, p.text, p.kind from passages p join topic_concepts tc on tc.topic_id=p.topic_id
                               where tc.concept_id=? and tc.relation in ('same','defines','narrower') and p.kind in ('explanation','remark','definition','list','case','warning')
                               and length(p.text) between 50 and 900 and p.topic_id in (select id from topics where source_id=?) order by p.id""", (cid, sid)).fetchall()
            k = 0
            for pid, text, kind in ps:
                rtype = None
                for pat, rt in T.RULE_CUES:
                    if re.search(pat, text, re.I):
                        rtype = rt; break
                if not rtype:
                    continue
                stmt = re.split(r"(?<=[.;:!?])\s+(?=[A-ZÀ-Þ«])", text)[0][:400]
                rid = db.execute("""insert into rules(statement,explanation,rule_type,origin,status,notes) values (?,?,?, 'extracted','draft',?)""",
                                 (stmt, text if len(text) > len(stmt) else None, "variation" if rtype == "usage" and re.search(r"familier|populaire|littéraire|vieilli|critiqué", text, re.I) else rtype,
                                  f"{kind} passage")).lastrowid
                db.execute("insert into rule_concepts(rule_id,concept_id,is_primary) values (?,?,1)", (rid, cid))
                db.execute("insert into rule_passages(rule_id,passage_id,support) values (?,?, 'states')", (rid, pid))
                n_rule += 1; k += 1
                if k >= 40:
                    break
    return n_def, n_ex, n_rule


def main():
    os.makedirs(C.DATA, exist_ok=True)
    if os.path.exists(C.UNIFIED_DB):
        os.remove(C.UNIFIED_DB)
    db = sqlite3.connect(C.UNIFIED_DB)
    db.executescript(open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read())
    db.execute("insert into schema_meta values ('built_at', ?)", (datetime.datetime.now().isoformat(timespec="seconds"),))
    for code in C.BOOKS:
        sid = copy_book(db, code)
        if sid:
            print(f"  {code}: copied")
    slug_id = load_concepts(db)
    n_rel = align(db, slug_id)
    n_def, n_ex, n_rule = evidence(db, slug_id)
    db.execute("insert into search_fts(kind,title,text,ref_id) select 'concept', name, coalesce(description,''), id from concepts")
    db.execute("insert into search_fts(kind,title,text,ref_id) select 'topic', coalesce(path,title), title, id from topics")
    db.execute("insert into search_fts(kind,title,text,ref_id) select 'passage', '', text, id from passages")
    db.execute("insert into search_fts(kind,title,text,ref_id) select 'example', '', text, id from examples")
    db.commit()
    fk = db.execute("pragma foreign_key_check").fetchall()
    ic = db.execute("pragma integrity_check").fetchone()[0]
    q = lambda s: db.execute(s).fetchone()[0]
    print(f"{C.UNIFIED_DB}: {q('select count(*) from sources')} sources, {q('select count(*) from pages')} pages, {q('select count(*) from topics')} topics, "
          f"{q('select count(*) from passages')} passages; {q('select count(*) from concepts')} concepts in {len(T.TREES)} trees; "
          f"alignments {dict(n_rel)}; {n_def} book definitions, {n_ex} book examples, {n_rule} draft rules; "
          f"{q('select count(*) from concepts c where c.parent_id is not null and not exists (select 1 from topic_concepts tc where tc.concept_id=c.id and tc.relation != ' + chr(39) + 'mentions' + chr(39) + ')')} concepts without an aligned section; "
          f"integrity {ic}, foreign-key errors {len(fk)}")


if __name__ == "__main__":
    main()
