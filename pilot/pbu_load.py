"""Load Le Petit bon usage (Grevisse) into the grammar schema: all pages + full outline as topics; passages/examples for a page range (pilot)."""
import sqlite3, re, sys, os, unicodedata, pymupdf
PDF = os.environ.get("PBU_PDF", "pdf/petit_bon_usage.pdf")
OUT = sys.argv[1]; P0, P1 = int(sys.argv[2]), int(sys.argv[3])      # pilot pdf-page range (inclusive)
if os.path.exists(OUT): os.remove(OUT)
db = sqlite3.connect(OUT); db.executescript(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_v1.sql")).read())
doc = pymupdf.open(PDF)
def nz(s): return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFD", s.replace("\xa0", " ").replace("’", "'").lower()).encode("ascii", "ignore").decode())

db.execute("INSERT INTO sources VALUES (1,'pbu','Le Petit bon usage de la langue française : Grammaire','Maurice Grevisse',NULL,NULL,'fr',?,?,?,?)",
           (os.path.basename(PDF), len(doc), "embedded text layer (ebook PDF), clean", "Outline (446 entries) of the PDF used as the topic tree."))
page_id = {}
for i, p in enumerate(doc, 1):
    cur = db.execute("INSERT INTO pages(source_id,pdf_page,printed_page,running_header,is_body,text_raw) VALUES (1,?,NULL,NULL,1,?)", (i, p.get_text())); page_id[i] = cur.lastrowid

# ---- topics = the PDF outline
toc = [(l, t.replace("\xa0", " ").strip(), pg) for l, t, pg in doc.get_toc()]
stack = {}; topics = []
for seq, (lvl, title, pg) in enumerate(toc):
    m = re.match(r"^(?:(PARTIE \d+|Chapitre \d+|\d+\.)\s*-?\s*)?(.*)$", title)
    parent = stack.get(lvl - 1)
    cur = db.execute("INSERT INTO topics(source_id,parent_id,seq,depth,number_label,title,start_page_id) VALUES (1,?,?,?,?,?,?)",
                     (parent, seq, lvl, m.group(1), title, page_id[pg]))
    stack[lvl] = cur.lastrowid; [stack.pop(k) for k in list(stack) if k > lvl]
    topics.append((cur.lastrowid, lvl, title, pg))
for k, (tid, lvl, title, pg) in enumerate(topics):                 # end page = page before the next topic of same or shallower depth
    end = len(doc)
    for (t2, l2, _, p2) in topics[k + 1:]:
        if l2 <= lvl: end = max(pg, p2 - (0 if p2 == pg else 1)) if p2 > pg else pg; break
    db.execute("UPDATE topics SET end_page_id=? WHERE id=?", (page_id[end], tid))

# ---- passages / examples for the pilot range
pilot = [t for t in topics if P0 <= t[3] <= P1]
lines = []                                                          # (pdf_page, text)
for pg in range(P0, P1 + 1):
    for ln in doc[pg - 1].get_text().split("\n"):
        if ln.strip(): lines.append((pg, ln.strip()))
CITE = re.compile(r"(?P<text>.+?)\s*\((?P<author>[A-ZÀ-ÖØ-ÞŒ][A-ZÀ-ÖØ-ÞŒ'’\-. ]{2,}),\s*(?P<work>(?:[^()]|\([^()]*\))+?),\s*(?P<year>\d{4})\)(?P<notes>(?:\s*\((?:[^()]|\([^()]*\))*\))*)", re.S)
cur_topic = None; ti = 0; seq = 0; para = []; para_pg = None; last_passage = None
def flush():
    global para, seq, last_passage
    if not para or cur_topic is None: para = []; return
    text = " ".join(para).replace("- ", "- "); text = re.sub(r"\s+", " ", text).strip()
    if not text: para = []; return
    m = re.match(r"^(\d+°|[a-z]\)|Remarques?)\b\s*", text)
    kind = "remark" if text.startswith("Remarque") else "case" if m and m.group(1)[0].isdigit() else "explanation"
    short = sum(len(x) for x in para) / len(para) < 22 and len(para) >= 4
    if short: kind = "list"
    if cur_title.endswith("Définition") and kind == "explanation": kind = "definition"
    seq += 1
    c = db.execute("INSERT INTO passages(topic_id,page_id,seq,kind,label,text) VALUES (?,?,?,?,?,?)", (cur_topic, page_id[para_pg], seq, kind, m.group(1) if m else None, text))
    last_passage = c.lastrowid; para = []
cur_title = ""
i = 0; nex = 0
while i < len(lines):
    pg, ln = lines[i]
    # heading?
    if nex < len(pilot):
        t = pilot[nex]
        for k in range(0, 3):
            if i + k < len(lines) and lines[i + k][0] == pg or (i + k < len(lines) and lines[i + k][0] == pg + 1):
                cand = nz(" ".join(x[1] for x in lines[i:i + k + 1]))
                if cand and cand == nz(t[2]):
                    flush(); cur_topic = t[0]; cur_title = t[2]; nex += 1; i += k + 1; para_pg = None; break
        else: cand = None
        if cand and cand == nz(t[2]) and para_pg is None and cur_topic == t[0]: continue
    if ln == "“":                                                   # quotation block -> examples
        flush(); j = i + 1; blk = []
        while j < len(lines) and lines[j][1] != "”": blk.append(lines[j][1]); j += 1
        joined = " ".join(blk); pos = 0; first_pg = lines[i + 1][0] if i + 1 < len(lines) else pg
        for m in CITE.finditer(joined):
            cit = db.execute("INSERT INTO citations(author,work,year,raw) VALUES (?,?,?,?)", (m["author"].strip(), m["work"].strip(), int(m["year"]), m.group(0)[len(m["text"]):].strip())).lastrowid
            notes = " ".join(re.findall(r"\(([^()]*)\)", m["notes"] or "")).strip() or None
            db.execute("INSERT INTO examples(passage_id,text,note,citation_id) VALUES (?,?,?,?)", (last_passage, re.sub(r"\s+", " ", m["text"]).strip(), notes, cit)); pos = m.end()
        i = j + 1; continue
    if para_pg is None: para_pg = pg
    if re.fullmatch(r"Remarques?", ln): flush(); para_pg = pg
    para.append(ln)
    nxt = lines[i + 1][1] if i + 1 < len(lines) else ""
    if (ln.endswith((".", ":", "?", "!", ".)", ")")) and (nxt[:1].isupper() or re.match(r"\d°", nxt) or nxt == "“")) or nxt == "“":
        flush(); para_pg = None
    i += 1
flush()
db.commit()
print("topics", db.execute("select count(*) from topics").fetchone(), "passages", db.execute("select count(*) from passages").fetchone(),
      "examples", db.execute("select count(*) from examples").fetchone(), "unmatched headings", len(pilot) - nex)
