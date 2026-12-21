"""Browser interface to the unified grammar database (standard library only).

Usage: python3 src/gui/server.py [--port 8765] [--db data/grammar.db]     then open http://localhost:8765

  * Hiérarchies: a clickable diagram of the concept trees (parts of speech, verb categories, syntactic units,
    syntactic functions); clicking a concept shows its definition, examples, the classes that can fill a function,
    each book's definition and the book sections that treat it.
  * Livres: the outline of every book as a tree, filterable by text, by book and by concept; a section shows its
    OCR / text-layer passages, or the PDF page itself (rendered, with the section highlighted), and opens the
    searchable PDF of output/ at that page.
"""
import sys, os, json, re, sqlite3, argparse, threading, mimetypes
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common as C

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
_local = threading.local()
DB_PATH = C.UNIFIED_DB


def db():
    if not hasattr(_local, "db"):
        _local.db = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, check_same_thread=False)
        _local.db.row_factory = sqlite3.Row
    return _local.db


def rows(sql, *args):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def one(sql, *args):
    r = db().execute(sql, args).fetchone()
    return dict(r) if r else None


# ------------------------------------------------------------------ API
def api_meta(q):
    return dict(sources=rows("select id, code, title, short_title, author, output_pdf, pdf_pages, layout, text_origin, printed_page_rule from sources order by id"),
                trees=rows("select id, slug, name, name_en, description from concepts where parent_id is null order by ord"),
                counts=one("""select (select count(*) from concepts) concepts, (select count(*) from topics) topics, (select count(*) from passages) passages,
                              (select count(*) from examples) examples, (select count(*) from rules) rules, (select count(*) from topic_concepts) alignments"""))


def api_concepts(q):
    return rows("""select c.id, c.parent_id, c.slug, c.name, c.name_en, c.tree, c.kind, c.depth, c.ord,
                          (select count(distinct t.source_id) from topic_concepts tc join topics t on t.id=tc.topic_id where tc.concept_id=c.id and tc.relation!='mentions') nbooks,
                          (select count(*) from topic_concepts tc where tc.concept_id=c.id) nrefs
                   from concepts c order by c.depth, c.ord""")


def api_concept(q, cid):
    c = one("select * from concepts where id=?", cid)
    if not c:
        return None
    c["parent"] = one("select id, name from concepts where id=?", c["parent_id"]) if c["parent_id"] else None
    c["children"] = rows("select id, name, name_en from concepts where parent_id=? order by ord", cid)
    c["labels"] = rows("""select l.label, l.label_type, s.short_title source from concept_labels l left join sources s on s.id=l.source_id
                          where l.concept_id=? order by l.label_type!='preferred', s.id is not null, s.id, l.label""", cid)
    c["definitions"] = rows("""select d.text, d.origin, s.code, s.short_title source, d.topic_id, t.path topic_path, p.pdf_page, p.pdf_half, p.printed_page, d.y
                               from concept_definitions d left join sources s on s.id=d.source_id left join topics t on t.id=d.topic_id left join pages p on p.id=d.page_id
                               where d.concept_id=? order by d.origin!='curated', s.id""", cid)
    exs = rows("""select e.id, e.text, e.origin, s.code, s.short_title source, ci.raw citation, e.topic_id, p.pdf_page, p.pdf_half, p.printed_page, e.y
                  from concept_examples ce join examples e on e.id=ce.example_id left join sources s on s.id=e.source_id
                  left join citations ci on ci.id=e.citation_id left join pages p on p.id=e.page_id where ce.concept_id=? order by ce.ord""", cid)
    for e in exs:
        e["spans"] = rows("select start_char, end_char, role from example_spans where example_id=? order by start_char", e["id"])
    c["examples"] = exs
    c["realized_by"] = rows("""select c2.id, c2.name, c2.tree from concept_relations r join concepts c2 on c2.id=r.to_concept_id
                               where r.from_concept_id=? and r.relation='realized_by' order by c2.tree, c2.depth, c2.ord""", cid)
    c["realizes"] = rows("""select c2.id, c2.name, c2.tree from concept_relations r join concepts c2 on c2.id=r.from_concept_id
                            where r.to_concept_id=? and r.relation='realized_by' order by c2.depth, c2.ord""", cid)
    c["related"] = rows("""select c2.id, c2.name, r.relation from concept_relations r join concepts c2 on c2.id = case when r.from_concept_id=? then r.to_concept_id else r.from_concept_id end
                           where (r.from_concept_id=? or r.to_concept_id=?) and r.relation not in ('realized_by')""", cid, cid, cid)
    c["references"] = rows("""select tc.relation, tc.score, tc.method, t.id topic_id, t.path, t.title, t.number_label, t.pdf_page, t.pdf_half, t.printed_page, t.y,
                                     s.id source_id, s.code, s.short_title source
                              from topic_concepts tc join topics t on t.id=tc.topic_id join sources s on s.id=t.source_id
                              where tc.concept_id=? order by s.id, case tc.relation when 'same' then 0 when 'defines' then 1 when 'narrower' then 2 else 3 end, t.seq""", cid)
    c["rules"] = rows("""select r.id, r.statement, r.rule_type, r.origin, r.status, s.short_title source, s.code, t.id topic_id, t.path, p.pdf_page, p.pdf_half, p.printed_page, ps.y0 y
                         from rule_concepts rc join rules r on r.id=rc.rule_id join rule_passages rp on rp.rule_id=r.id join passages ps on ps.id=rp.passage_id
                         join topics t on t.id=ps.topic_id join sources s on s.id=t.source_id join pages p on p.id=ps.page_id
                         where rc.concept_id=? order by s.id, r.id limit 200""", cid)
    return c


def api_topics(q):
    sid = q.get("source", [None])[0]
    where, args = ("where t.source_id=?", [sid]) if sid else ("", [])
    return rows(f"""select t.id, t.parent_id, t.source_id, t.title, t.number_label, t.depth, t.topic_type, t.pdf_page, t.pdf_half, t.printed_page, t.y,
                           (select group_concat(tc.concept_id || ':' || tc.relation) from topic_concepts tc where tc.topic_id=t.id) concepts
                    from topics t {where} order by t.source_id, t.seq""", *args)


def api_topic(q, tid):
    t = one("""select t.*, s.code, s.short_title source, s.output_pdf, s.layout, sp.seq start_seq, ep.seq end_seq
               from topics t join sources s on s.id=t.source_id left join pages sp on sp.id=t.start_page_id left join pages ep on ep.id=t.end_page_id where t.id=?""", tid)
    if not t:
        return None
    end_seq = t["end_seq"] if t["end_seq"] is not None else t["start_seq"]
    if end_seq - t["start_seq"] > 40:
        end_seq = t["start_seq"] + 40
    t["pages"] = rows("select id, pdf_page, pdf_half, printed_page, text_source, text_quality from pages where source_id=? and seq between ? and ? order by seq",
                      t["source_id"], t["start_seq"], end_seq)
    # passages of this section and of its subsections (up to the end of the section)
    t["passages"] = rows("""select ps.id, ps.kind, ps.label, ps.text, p.pdf_page, p.pdf_half, p.printed_page, ps.y0, ps.topic_id, tt.title topic_title
                            from passages ps join pages p on p.id=ps.page_id join topics tt on tt.id=ps.topic_id
                            where tt.source_id=? and p.seq between ? and ? order by p.seq, ps.seq limit 1500""", t["source_id"], t["start_seq"], end_seq)
    # keep only passages from the section start to its end
    sy, ey = t["y"] or 0, t["end_y"]
    out = []
    for ps in t["passages"]:
        if ps["pdf_page"] == t["pdf_page"] and (ps["pdf_half"] or "") == (t["pdf_half"] or "") and (ps["y0"] or 0) < sy - 1:
            continue
        if ey is not None and ps["pdf_page"] == t["end_pdf_page"] and (ps["y0"] or 0) >= ey - 1 and t["end_seq"] == end_seq:
            continue
        out.append(ps)
    t["passages"] = out
    t["concepts"] = rows("""select c.id, c.name, c.tree, tc.relation, tc.method from topic_concepts tc join concepts c on c.id=tc.concept_id where tc.topic_id=?
                            order by case tc.relation when 'same' then 0 when 'defines' then 1 when 'narrower' then 2 else 3 end""", tid)
    t["ancestors"] = []
    p = t["parent_id"]
    while p:
        a = one("select id, title, number_label, parent_id from topics where id=?", p)
        t["ancestors"].insert(0, a); p = a["parent_id"]
    t["children"] = rows("select id, title, number_label, pdf_page, printed_page from topics where parent_id=? order by seq", tid)
    t["refs_out"] = rows("""select r.raw_text, r.ref_kind, tt.id topic_id, tt.title, p.pdf_page, p.printed_page from source_refs r left join topics tt on tt.id=r.to_topic_id
                            left join pages p on p.id=r.to_page_id where r.from_topic_id=? and r.ref_kind in ('see','pdf_link') and r.resolved=1 limit 100""", tid)
    t["examples"] = rows("select e.text, ci.raw citation from examples e left join citations ci on ci.id=e.citation_id where e.topic_id=? limit 60", tid)
    return t


def api_search(q):
    term = q.get("q", [""])[0].strip()
    if len(term) < 2:
        return []
    fts = " ".join(f'"{w}"*' for w in re.findall(r"[\w’'-]+", term))
    # notions first, then section titles, then passages: each kind ranked on its own
    res = []
    for kind, n in (("concept", 10), ("topic", 20), ("passage", 50)):
        res += rows("""select kind, ref_id, snippet(search_fts, 2, '[', ']', '…', 12) snip from search_fts
                       where search_fts match ? and kind = ? order by rank limit ?""", fts, kind, n)
    out = []
    for r in res:
        if r["kind"] == "concept":
            c = one("select id, name, path from concepts where id=?", r["ref_id"]); out.append(dict(kind="concept", id=c["id"], title=c["name"], sub=c["path"]))
        elif r["kind"] == "topic":
            t = one("select t.id, t.path, s.short_title src from topics t join sources s on s.id=t.source_id where t.id=?", r["ref_id"]); out.append(dict(kind="topic", id=t["id"], title=t["path"], sub=t["src"]))
        elif r["kind"] == "passage":
            p = one("select ps.topic_id, t.path, s.short_title src, pg.printed_page, pg.pdf_page from passages ps join topics t on t.id=ps.topic_id join sources s on s.id=t.source_id join pages pg on pg.id=ps.page_id where ps.id=?", r["ref_id"])
            out.append(dict(kind="passage", id=p["topic_id"], title=r["snip"], sub=f"{p['src']} · {p['path']} · p. {p['printed_page'] or p['pdf_page']}"))
    low = term.lower()
    out.sort(key=lambda o: (["concept", "topic", "passage"].index(o["kind"]), not o["title"].lower().startswith(low)))
    return out


_analyze_lock = threading.Lock()
_concept_index = None


def api_analyze(q):
    """Sentence analysis with spaCy (src/analyze.py), every part linked to a notion of the database."""
    global _concept_index
    text = q.get("q", [""])[0].strip()[:600]
    if not text:
        return dict(error="phrase vide")
    try:
        import analyze as A
    except ImportError as e:
        return dict(error=f"spaCy n’est pas installé pour ce Python ({sys.executable}) : pip install spacy && python -m spacy download fr_core_news_lg")
    with _analyze_lock:                          # one spaCy pipeline, shared by the server threads
        try:
            _concept_index = _concept_index or A.concept_index(DB_PATH)
            return A.analyze(text, _concept_index)
        except (ImportError, RuntimeError) as e:
            return dict(error=str(e))


# ------------------------------------------------------------------ page images and PDFs
_docs = {}


def page_png(code, pdf_page, half, hl, dpi):
    import pymupdf
    key = code
    if key not in _docs:
        path = C.output_pdf(code) if os.path.exists(C.output_pdf(code)) else C.book_pdf(code)
        _docs[key] = pymupdf.open(path)
    doc = _docs[key]
    page = doc[pdf_page - 1]
    W, H = page.rect.width, page.rect.height
    clip = pymupdf.Rect(0, 0, W, H)
    if half == "L":
        clip = pymupdf.Rect(0, 0, W / 2, H)
    elif half == "R":
        clip = pymupdf.Rect(W / 2, 0, W, H)
    pix = page.get_pixmap(dpi=dpi, clip=clip)     # clip is in displayed (rotated) page space
    if hl:
        try:
            y0, y1 = [float(v) for v in hl.split(",")]
            from PIL import Image, ImageDraw
            import io
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            sc = pix.height / clip.height
            ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            d.rectangle([0, max(0, (y0 - clip.y0) * sc), 8, min(img.height, (y1 - clip.y0) * sc)], fill=(230, 120, 0, 220))
            d.rectangle([8, max(0, (y0 - clip.y0) * sc), img.width, min(img.height, (y1 - clip.y0) * sc)], fill=(255, 200, 0, 45))
            img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
            buf = io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()
        except Exception:
            pass
    return pix.tobytes("png")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        extra = extra or {}
        extra.setdefault("Cache-Control", "no-cache")      # page images override this; the databases can be rebuilt any time
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = unquote(u.path)
        try:
            m = re.fullmatch(r"/api/(\w+)(?:/(\d+))?", path)
            if m:
                fn = {"meta": api_meta, "concepts": api_concepts, "concept": api_concept, "topics": api_topics, "topic": api_topic, "search": api_search, "analyze": api_analyze}.get(m.group(1))
                if not fn:
                    return self.send(404, b"{}")
                res = fn(q, int(m.group(2))) if m.group(2) else fn(q)
                if res is None:
                    return self.send(404, b"{}")
                return self.send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))
            m = re.fullmatch(r"/page/(\w+)/(\d+)\.png", path)
            if m:
                png = page_png(m.group(1), int(m.group(2)), q.get("half", [""])[0], q.get("hl", [""])[0], int(q.get("dpi", ["110"])[0]))
                return self.send(200, png, "image/png", {"Cache-Control": "max-age=60"})
            m = re.fullmatch(r"/pdf/(\w+)\.pdf", path)
            if m and m.group(1) in C.BOOKS:
                return self.send_file(C.output_pdf(m.group(1)) if os.path.exists(C.output_pdf(m.group(1))) else C.book_pdf(m.group(1)), "application/pdf")
            if path in ("/", ""):
                path = "/index.html"
            f = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
            if f.startswith(STATIC) and os.path.isfile(f):
                return self.send_file(f, mimetypes.guess_type(f)[0] or "application/octet-stream")
            return self.send(404, b"not found", "text/plain")
        except BrokenPipeError:
            pass
        except Exception as e:
            import traceback; traceback.print_exc()
            return self.send(500, json.dumps({"error": str(e)}).encode(), "application/json")

    def send_file(self, f, ctype):
        size = os.path.getsize(f)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = size - int(m.group(2))
                status = 206
        end = min(end, size - 1)
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(f, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk); left -= len(chunk)


def main():
    global DB_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--db", default=C.UNIFIED_DB)
    a = ap.parse_args()
    DB_PATH = os.path.abspath(a.db)
    if not os.path.exists(DB_PATH):
        sys.exit(f"{DB_PATH} not found: run src/build_unified_db.py first")
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"Grammar browser on http://{a.host}:{a.port}  (database {DB_PATH})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
