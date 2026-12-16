"""Builds grammar_model_demo.db: real content from all four books mapped into schema v2, then runs the queries the model must answer."""
import sqlite3, json, os, re, pymupdf
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); H = os.environ.get("GRAMMAR_WORK", os.path.join(ROOT, "work")); OUT = os.path.join(H, "grammar_model_demo.db")
if os.path.exists(OUT): os.remove(OUT)
db = sqlite3.connect(OUT); db.executescript(open(os.path.join(ROOT, "schema.sql")).read())
q = lambda s, *a: db.execute(s, a); one = lambda s, *a: db.execute(s, a).fetchone()[0]
ens = {x["pdf_page"]: x["text"] for x in (json.loads(l) for f in ("ens_a", "ens_b") for l in open(f"{H}/{f}.jsonl"))}
ex5 = {x["pdf_page"]: x for x in map(json.loads, open(f"{H}/ex500.jsonl"))}
v1 = sqlite3.connect(f"{H}/grammar_pilot.db")                       # pilot extraction of the Petit bon usage (schema v1)

# ---- sources
def src(code, title, author, kind, aud, origin, pages=None): return q("insert into sources(code,title,author,source_kind,audience,text_origin,pdf_pages) values (?,?,?,?,?,?,?)", code, title, author, kind, aud, origin, pages).lastrowid
S_PBU = src("pbu", "Le Petit bon usage de la langue française", "Maurice Grevisse", "reference_grammar", "general", "embedded text layer", 1496)
S_ENS = src("grev_ens", "Le Grevisse de l’enseignant", "Grevisse", "school_grammar", "teachers", "OCR (Tesseract fra)", 468)
S_ETU = src("grev_etu", "Le Grevisse de l’étudiant", "Cécile Narjoux", "reference_grammar", "CAPES/agrégation Lettres", "OCR (Tesseract fra), double-page spreads", 387)
S_500 = src("ex500_b2", "Les 500 exercices de grammaire B2 (avec corrigés)", None, "workbook", "B2 learners", "OCR (Tesseract fra), double-page spreads", 131)
def page(s, pdf, printed, text, half="", qual="clean"): return q("insert into pages(source_id,pdf_page,pdf_half,printed_page,text_raw,text_quality) values (?,?,?,?,?,?)", s, pdf, half, printed, text, qual).lastrowid
def topic(s, parent, seq, depth, ttype, num, title, pg=None): return q("insert into topics(source_id,parent_id,seq,depth,topic_type,number_label,title,start_page_id) values (?,?,?,?,?,?,?,?)", s, parent, seq, depth, ttype, num, title, pg).lastrowid
def passage(t, p, seq, kind, text, label=None, heading=None, parent=None): return q("insert into passages(topic_id,page_id,seq,kind,label,heading,text,parent_passage_id) values (?,?,?,?,?,?,?,?)", t, p, seq, kind, label, heading, text, parent).lastrowid

# ---- PBU: reuse the pilot rows (passages 20-24 of the preposition chapter)
pbu_pg = page(S_PBU, 729, None, v1.execute("select text_raw from pages where pdf_page=729").fetchone()[0])
pbu_ch = topic(S_PBU, None, 1, 2, "chapter", "Chapitre 7", "La préposition", pbu_pg)
pbu_t4 = topic(S_PBU, pbu_ch, 2, 3, "section", "4.", "L’emploi des prépositions", pbu_pg)
pbu_t41 = topic(S_PBU, pbu_t4, 3, 4, "subsection", "1.", "Les prépositions à, de, en se répètent", pbu_pg)
pbu_t42 = topic(S_PBU, pbu_t4, 4, 4, "subsection", "2.", "Les prépositions à, de, en ne se répètent pas", pbu_pg)
pbu_p = {}
for seq, t in ((20, pbu_t41), (21, pbu_t42), (22, pbu_t42), (23, pbu_t42), (24, pbu_t42)):
    kind, label, text = v1.execute("select kind,label,text from passages where seq=?", (seq,)).fetchone()
    pbu_p[seq] = passage(t, pbu_pg, seq, "case" if label else "explanation", text, label)
pbu_t6 = topic(S_PBU, pbu_ch, 6, 3, "section", "6.", "Remarques sur quelques prépositions", pbu_pg)
pbu_p[27] = passage(pbu_t6, pbu_pg, 27, "explanation", v1.execute("select text from passages where seq=27").fetchone()[0])
pbu_conj = topic(S_PBU, None, 5, 3, "chapter", "Chapitre 3", "Les propositions subordonnées conjonctives")
for ptxt, eid in v1.execute("select e.text, e.id from examples e join passages p on p.id=e.passage_id where p.seq=20 limit 2"):
    ex = q("insert into examples(passage_id,text) values (?,?)", pbu_p[20], ptxt).lastrowid

# ---- Enseignant: printed page = pdf page - 2
e201 = page(S_ENS, 201, "199", ens[201], qual="ocr"); e204 = page(S_ENS, 204, "202", ens[204], qual="ocr")
en_ch = topic(S_ENS, None, 1, 2, "chapter", "7", "La préposition", None)
en_adv = topic(S_ENS, None, 2, 2, "chapter", "6", "L’adverbe", None)
en_t3 = topic(S_ENS, en_ch, 3, 3, "section", "3.", "La répétition des prépositions", e204)
en_t0 = topic(S_ENS, en_ch, 4, 3, "section", "1.", "Définition", e201)
en_compl = topic(S_ENS, None, 5, 2, "chapter", "9", "La proposition subordonnée complétive")
t201 = ens[201]; i = re.search(r"La préposition et l.adverbe", t201).start(); j = t201.index("La préposition et la conjonction de coordination")
box = passage(en_t0, e201, 1, "explanation", t201[i:j].split("Comment distinguer")[0].strip(), heading="La préposition et l’adverbe")
test_box = passage(en_t0, e201, 2, "test", t201[i:j][t201[i:j].index("Comment distinguer"):].strip(), label="Test 1 / Test 2", heading="Comment distinguer la préposition et l’adverbe ?")
t204 = ens[204]; k = t204.index("La répétition des prépositions")
en_rep = passage(en_t3, e204, 1, "explanation", t204[k:re.search(r"D.une manière générale", t204).start()].strip())
en_travers = passage(en_t3, e204, 0, "remark", "À travers ne se construit jamais avec de ; au travers veut toujours de.", label="Remarque")
q("insert into source_refs(from_passage_id,raw_text,ref_kind,to_topic_id,resolved) values (?,?,?,?,1)", box, "➤ L’adverbe (3.6 p. 188)", "see", en_adv)

# ---- Étudiant: topics only (outline read from the OCR'd Sommaire; page links not yet resolved)
et7 = topic(S_ETU, None, 1, 2, "chapter", "CHAPITRE 7", "La préposition")
for n, (num, tt) in enumerate((("1.", "Définition"), ("2.", "Syntaxe de la préposition"), ("3.", "Sémantique de la préposition")), 2): topic(S_ETU, et7, n, 3, "section", num, tt)
et_conj = topic(S_ETU, None, 6, 2, "chapter", "CHAPITRE 4", "La proposition conjonctive")

# ---- Workbook: exercise 61 of the OCR'd page (left half of pdf page 33); numbering restarts per unit, so (unit, number) is the key
w33 = page(S_500, 33, None, ex5[33]["L"], half="L", qual="ocr")
txt = ex5[33]["L"]; a = txt.index("Une jeune femme vient"); b = txt.index("b) Classez")
ex61 = q("insert into exercises(source_id,page_id,number_label,instruction,origin) values (?,?,?,?, 'book')", S_500, w33, "61", "Complétez le texte avec les prépositions à ou de. / Classez les verbes selon leurs constructions.").lastrowid
q("insert into exercise_materials(exercise_id,seq,kind,content) values (?,1,'text',?)", ex61, txt[a:b].strip())
pa = q("insert into exercise_parts(exercise_id,seq,label,instruction,item_type) values (?,1,'a','Complétez le texte avec les prépositions à ou de.','fill_blank')", ex61).lastrowid
pb = q("insert into exercise_parts(exercise_id,seq,label,instruction,item_type) values (?,2,'b','Classez les verbes dans le tableau selon leurs constructions.','classify')", ex61).lastrowid
it1 = q("insert into exercise_items(part_id,seq,label,prompt) values (?,1,'1','Une jeune femme vient d’accuser un chanteur très connu ___ harcèlement sexuel.')", pa).lastrowid
it2 = q("insert into exercise_items(part_id,seq,label,prompt) values (?,2,'2','… le tribunal l’oblige ___ être présent durant tout le procès')", pa).lastrowid

# ---- concepts, terminology, alignments
def concept(slug, name, kind, parent=None): return q("insert into concepts(parent_id,slug,name,kind) values ((select id from concepts where slug=?),?,?,?)", parent, slug, name, kind).lastrowid
c_prep = concept("preposition", "La préposition", "word_class"); c_rep = concept("preposition.repetition", "Répétition de la préposition", "phenomenon", "preposition")
c_adv = concept("adverbe", "L’adverbe", "word_class"); c_compl = concept("subordonnee.completive", "Proposition subordonnée complétive", "construction")
q("insert into concept_relations values (?,?, 'contrasts_with', 'test de suppression / transitivité')", c_prep, c_adv)
for c, lab, s in ((c_compl, "proposition conjonctive", S_PBU), (c_compl, "proposition subordonnée complétive", S_ENS), (c_compl, "proposition conjonctive (essentielle ou pure)", S_ETU), (c_prep, "préposition", S_PBU)):
    q("insert into concept_labels(concept_id,label,source_id,label_type) values (?,?,?, 'source_term')", c, lab, s)
for t, c, rel in ((pbu_ch, c_prep, "same"), (en_ch, c_prep, "same"), (et7, c_prep, "same"), (pbu_t41, c_rep, "same"), (pbu_t42, c_rep, "same"), (en_t3, c_rep, "same"),
                  (pbu_conj, c_compl, "same"), (en_compl, c_compl, "same"), (et_conj, c_compl, "overlaps"), (en_adv, c_adv, "same")):
    q("insert into topic_concepts(topic_id,concept_id,relation) values (?,?,?)", t, c, rel)
q("insert into exercise_concepts values (?,?)", ex61, c_prep)

# ---- rules, traced to several books
def rule(stmt, rtype, concept_id, origin="curated", expl=None):
    rid = q("insert into rules(statement,explanation,rule_type,origin,status) values (?,?,?,?, 'draft')", stmt, expl, rtype, origin).lastrowid
    q("insert into rule_concepts values (?,?,1)", rid, concept_id); return rid
r1 = rule("Les prépositions à, de, en se répètent devant chaque complément coordonné.", "usage", c_rep)
r2 = rule("Exception : à, de, en ne se répètent pas quand les compléments forment une locution.", "exception", c_rep)
r3 = rule("Exception : à, de, en ne se répètent pas quand les compléments désignent le même être ou le même objet.", "exception", c_rep)
r4 = rule("Exception : à, de, en ne se répètent pas quand les compléments désignent un groupe ou une idée unique.", "exception", c_rep)
r5 = rule("À travers ne se construit jamais avec de ; au travers veut toujours de.", "form", c_prep)
r6 = rule("Pour distinguer la préposition de l’adverbe : la préposition est transitive (elle introduit un terme), l’adverbe n’introduit rien.", "diagnostic", c_prep)
for r, p, sup in ((r1, pbu_p[20], "states"), (r1, en_rep, "states"), (r2, pbu_p[21], "states"), (r2, en_rep, "states"), (r3, pbu_p[22], "states"), (r4, pbu_p[24], "states"), (r4, en_rep, "states"), (r5, en_travers, "states"), (r5, pbu_p[27], "states"), (r6, box, "states"), (r6, test_box, "states")):
    q("insert into rule_passages values (?,?,?)", r, p, sup)
for x in (r2, r3, r4): q("insert into rule_relations(from_rule_id,to_rule_id,relation) values (?,?, 'exception_of')", x, r1)
q("insert into rule_relations(from_rule_id,to_rule_id,relation,note) values (?,?, 'contrasts_with','préposition vs adverbe')", r6, r6) if False else None
q("insert into rule_steps(rule_id,seq,text) values (?,1,'Test 1 : supprimer l’élément pour vérifier la transitivité.')", r6)
q("insert into rule_steps(rule_id,seq,text) values (?,2,'Test 2 : substituer un autre adverbe pour vérifier qu’il s’agit bien d’un adverbe.')", r6)
# an example with annotated spans (tested word = cloze) and the book's own analysis
exm = q("insert into examples(passage_id,text,gloss) values (?,?,?)", box, "Le voilier avance silencieusement sur la mer.", "adv. / prép.").lastrowid
for word, role, lab in (("silencieusement", "word_class", "adv."), ("sur", "target", "prép.")):
    s = "Le voilier avance silencieusement sur la mer.".index(word); q("insert into example_spans(example_id,start_char,end_char,role,label) values (?,?,?,?,?)", exm, s, s + len(word), role, lab)
q("insert into rule_examples values (?,?, 'illustrates')", r6, exm)
q("insert into item_rules values (?,?)", it1, r1) if False else None
# derived cards
for rid, st in db.execute("select id, statement from rules").fetchall():
    q("insert into flashcards(card_type,front,back,rule_id,origin) values ('rule',?,?,?, 'derived')", "Rappelez la règle.", st, rid)
sp = one("select start_char from example_spans where role='target'"); ee = db.execute("select text from examples where id=?", (exm,)).fetchone()[0]
q("insert into flashcards(card_type,front,back,example_id,origin) values ('cloze',?,?,?, 'derived')", ee[:sp] + "___" + ee[sp + 3:], ee[sp:sp + 3], exm)
q("insert into search_fts(kind,title,text,ref_id) select 'passage', t.title, p.text, p.id from passages p join topics t on t.id=p.topic_id")
db.commit()

# ---- the questions the model has to answer
chk = lambda name, rows, expect: print(("PASS" if expect(rows) else "FAIL"), name, rows if len(str(rows)) < 330 else str(rows)[:330] + "…")
print("integrity:", db.execute("pragma integrity_check").fetchone(), "fk:", db.execute("pragma foreign_key_check").fetchall())
chk("1. Which books discuss 'subordonnée complétive', and under what name?",
    db.execute("select s.code, cl.label from concept_labels cl join sources s on s.id=cl.source_id where cl.concept_id=? and s.code!='pbu' or (cl.concept_id=? and s.code='pbu') order by s.code", (c_compl, c_compl)).fetchall(), lambda r: len(r) == 3)
chk("2. Every book's topic for the concept 'préposition', with relation",
    db.execute("select s.code, t.title, tc.relation from topic_concepts tc join topics t on t.id=tc.topic_id join sources s on s.id=t.source_id where tc.concept_id=? order by s.code", (c_prep,)).fetchall(), lambda r: len(r) == 3)
chk("3. Rule 1: supporting passages across books",
    db.execute("select s.code, pg.printed_page, rp.support from rule_passages rp join passages p on p.id=rp.passage_id join pages pg on pg.id=p.page_id join topics t on t.id=p.topic_id join sources s on s.id=t.source_id where rp.rule_id=?", (r1,)).fetchall(), lambda r: {x[0] for x in r} == {"pbu", "grev_ens"})
chk("4. Coverage gaps: a book whose topic is aligned with the rule's concept but has no supporting passage (candidates for review)",
    db.execute("""select r.statement, s.code from rules r join rule_concepts rc on rc.rule_id=r.id join topic_concepts tc on tc.concept_id=rc.concept_id join topics t on t.id=tc.topic_id join sources s on s.id=t.source_id
       where r.id=? and not exists (select 1 from rule_passages rp join passages p on p.id=rp.passage_id join topics t2 on t2.id=p.topic_id where rp.rule_id=r.id and t2.source_id=s.id) group by s.id""", (r3,)).fetchall(), lambda r: [x[1] for x in r] == ["grev_ens"])
chk("5. Exceptions to rule 1", db.execute("select count(*) from rule_relations where to_rule_id=? and relation='exception_of'", (r1,)).fetchall(), lambda r: r[0][0] == 3)
chk("6. Diagnostic rule with ordered steps and annotated example",
    db.execute("select r.rule_type, (select count(*) from rule_steps where rule_id=r.id), (select count(*) from rule_examples re join example_spans sp on sp.example_id=re.example_id where re.rule_id=r.id) from rules r where r.id=?", (r6,)).fetchall(), lambda r: r[0] == ("diagnostic", 2, 2))
chk("7. Book's own cross-reference resolved to a topic", db.execute("select sr.raw_text, t.title from source_refs sr join topics t on t.id=sr.to_topic_id").fetchall(), lambda r: len(r) == 1)
chk("8. Workbook exercise: parts, items, source page (half-page of a spread)",
    db.execute("select e.number_label, count(distinct ep.id), count(ei.id), pg.pdf_page||pg.pdf_half from exercises e join exercise_parts ep on ep.exercise_id=e.id left join exercise_items ei on ei.part_id=ep.id join pages pg on pg.id=e.page_id group by e.id").fetchall(), lambda r: r[0][1:] == (2, 2, "33L"))
chk("9. Cloze card generated from the annotated span", db.execute("select front, back from flashcards where card_type='cloze'").fetchall(), lambda r: r[0][1] == "sur")
chk("10. Full-text search across books", db.execute("select title, snippet(search_fts,2,'[',']','…',6) from search_fts where search_fts match 'travers' ").fetchall(), lambda r: len(r) >= 1)
print("tables with rows:", sum(1 for (n,) in db.execute("select name from sqlite_master where type='table' and name not like 'search_fts%'") if db.execute(f"select count(*) from {n}").fetchone()[0] > 0), "of", db.execute("select count(*) from sqlite_master where type='table' and name not like 'search_fts%'").fetchone()[0])
