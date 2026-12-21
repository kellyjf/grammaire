"""Build one database per book from its OCR/text records: data/books/<code>.db

Usage: python3 src/build_book_db.py <book-code|all>

Steps (each is a function below):
  1. pages        book pages in reading order, with printed page numbers (read on the page, then a book-wide offset)
  2. outline      the book's own table of contents as a tree (PDF bookmarks, a linked printed TOC, or a curated outline
                  file), each section located at the heading on its first page when the heading can be found
  3. headings     (books with scan_headings) numbered headings found in the body ('2.3 Voyelles nasales / orales')
                  added under the chapters of the outline file
  4. lines        every text line, attached to the section it falls in
  5. passages     paragraphs typed by simple cues (definition, remark, test, list, example block...)
  6. examples     italic sentences of the text layer, with their literary citation when there is one
  7. references   the book's own pointers: PDF links, '(3.6 p. 188)', '(› p. 326)', '§ 236', lines of the printed
                  table of contents, page numbers of the index
  8. index        the book's alphabetical index of notions
"""
import sys, os, re, json, sqlite3, statistics, difflib, datetime, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))

# Book-specific facts that the generic steps need. Pages are PDF pages, half 'L'/'R' for spreads.
EXTRA = {
    "pbu": dict(toc_pages=[], index_pages=[], ref_patterns=[]),
    "precis": dict(toc_pages=[(p, "") for p in range(314, 319)], index_pages=[(p, "") for p in range(306, 314)],
                   ref_patterns=["section"],
                   # OCR damage in the printed table of contents (pp. 314-318), checked against the page images
                   toc_fixes=[(r"^Chapitre 1\. Le nom$", "Chapitre I. Le nom"), (r"^A De.f.*", "A. Définitions et espèces"),
                              (r"^1n1 ons e es e es$", None), (r"^1 D .f.$", "1. Définition"), (r"^e InItIon$", None),
                              (r"^ka Les adjectifs", "A. Les adjectifs"), (r"^Chapitre I ?l\. ", "Chapitre II. "),
                              (r"^Chapitre I ?ll\. ", "Chapitre III. "),
                              (r"^(Chapitre V\. Le verbe).*", r"\1", 139)],   # the book's own link points to p. 39
                   extra_parts=[("Appendices", 279, 281), ("Annexes", 289, 291)]),
    "etudiant": dict(toc_pages=[(4, "R")] + [(p, h) for p in range(5, 15) for h in "LR"] + [(15, "L")],
                     index_pages=[(376, "R")] + [(p, h) for p in range(377, 386) for h in "LR"], scan_headings=True,
                     ref_patterns=["arrow_page"]),
    "enseignant": dict(toc_pages=[(p, "") for p in range(4, 10)], index_pages=[(p, "") for p in range(456, 469)],
                       ref_patterns=["chapter_page"]),
}


def load_records(code):
    recs = [json.loads(l) for l in open(C.ocr_path(code), encoding="utf-8")]
    recs.sort(key=lambda r: (r["pdf_page"], r["half"]))
    return recs


def median(xs, default=0):
    xs = [x for x in xs if x]
    return statistics.median(xs) if xs else default


def similar(a, b):
    return difflib.SequenceMatcher(None, C.fold(a), C.fold(b)).ratio()


# ---------------------------------------------------------------- 1. pages
def build_pages(db, code, recs):
    """Insert pages; printed page = the number read on most pages minus their position (book-wide mode)."""
    det = {}
    offs = collections.Counter()
    for i, r in enumerate(recs):
        ls = r["lines"]
        for l in ls[:2] + ls[-2:]:
            t = l["t"].strip(" |.‘’'—-")
            if re.fullmatch(r"\d{1,3}", t) and (l["b"][1] < r["h"] * 0.12 or l["b"][3] > r["h"] * 0.88):
                det[i] = t; offs[int(t) - i] += 1
    rule = None
    offset = None
    if offs and offs.most_common(1)[0][1] >= max(10, len(recs) // 5):
        offset = offs.most_common(1)[0][0]
        share = offs[offset] / max(1, len(det))
        rule = f"printed page = reading-order position {offset:+d} (agrees with {offs[offset]} of {len(det)} page numbers read on the pages, {share:.0%})"
    elif C.BOOKS[code].get("printed_offset") is not None:
        offset = C.BOOKS[code]["printed_offset"] + 1          # position is 0-based, pdf_page 1-based
        rule = f"printed page = PDF page {C.BOOKS[code]['printed_offset']:+d}"
    else:
        rule = "no printed page numbers (cite the PDF page)"
    ids = {}
    for i, r in enumerate(recs):
        printed = str(i + offset) if offset is not None and i + offset > 0 else None
        txt = "\n".join(l["t"] for l in r["lines"])
        b = r["box"]
        cur = db.execute("""insert into pages(seq,pdf_page,pdf_half,printed_page,printed_page_detected,x0,y0,x1,y1,pdf_width,pdf_height,
                            text_source,text_quality,text_raw) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (i, r["pdf_page"], r["half"], printed, det.get(i), b[0], b[1], b[2], b[3], r["w"], r["h"], r["src"], r["quality"], txt))
        ids[(r["pdf_page"], r["half"])] = cur.lastrowid
        r["page_id"] = cur.lastrowid; r["seq"] = i
    return ids, rule


# ---------------------------------------------------------------- 2. outline
TYPE_BY_LEVEL = {1: "part", 2: "chapter", 3: "section", 4: "subsection", 5: "subsubsection"}


def outline_bookmarks(code, recs):
    doc = pymupdf.open(C.book_pdf(code))
    out = []
    for lvl, title, pg, dest in doc.get_toc(simple=False):
        if pg < 1:
            continue
        title = C.clean(title)
        m = re.match(r"^(PARTIE \d+|Chapitre \d+|\d+\.)\s*-?\s*(.*)$", title)
        num, t = (m.group(1), m.group(2)) if m and m.group(2) else ("", title)
        y = None
        if isinstance(dest, dict) and dest.get("to") is not None:
            y = float(dest["to"].y)
        typ = {1: "part", 2: "chapter", 3: "section", 4: "subsection"}.get(lvl, "subsubsection")
        if lvl == 1 and not num.startswith("PARTIE"):
            typ = "front_matter" if pg < 30 else "appendix"
        out.append(dict(level=lvl, type=typ, number=num, title=t, pdf_page=pg, half="", y=y, printed=None, located="link" if y is not None else "page"))
    return out


def outline_linked_toc(code, recs, extra):
    """A printed table of contents whose page numbers are PDF links (the Précis)."""
    doc = pymupdf.open(C.book_pdf(code))
    byp = {r["pdf_page"]: r for r in recs}
    out = []
    for p, _ in extra["toc_pages"]:
        page = doc[p - 1]
        links = [l for l in page.get_links() if l.get("kind") == pymupdf.LINK_GOTO]
        rows = {}
        for l in byp[p]["lines"]:
            x0, y0, x1, y1 = l["b"]
            if x0 > 520 or re.fullmatch(r"[\W\d]*", l["t"]) or "TABLE DES MATI" in l["t"] or "avec liens" in l["t"] or l["s"] > 30:
                continue
            key = round((y0 + y1) / 2 / 6)
            rows.setdefault(key, []).append(l)
        entries = []
        for key in sorted(rows):
            ls = sorted(rows[key], key=lambda l: l["b"][0])
            t = C.clean(" ".join(l["t"] for l in ls))
            t = re.sub(r"(\s*[.·•,…]\s*){2,}.*$", "", t).strip(" .")
            yc = (ls[0]["b"][1] + ls[0]["b"][3]) / 2
            entries.append(dict(t=t, yc=yc, x=ls[0]["b"][0], bold=any(l["f"] & 1 for l in ls), size=max(l["s"] for l in ls), bbox=ls[0]["b"]))
        for e in entries:
            cand = [l for l in links if abs((l["from"].y0 + l["from"].y1) / 2 - e["yc"]) < 9]
            e["target"] = min(cand, key=lambda l: abs((l["from"].y0 + l["from"].y1) / 2 - e["yc"]))["page"] + 1 if cand else None
            e["link"] = min(cand, key=lambda l: abs((l["from"].y0 + l["from"].y1) / 2 - e["yc"])) if cand else None
        for e in entries:
            e["toc_page"] = p
        out.extend(entries)
    fixed = []
    for e in out:
        for fx in extra.get("toc_fixes", []):
            pat, rep = fx[0], fx[1]
            if re.search(pat, e["t"]):
                if len(fx) > 2:
                    e["target"] = fx[2]
                e["t"] = None if rep is None else re.sub(pat, rep, e["t"])
                break
        if e["t"]:
            fixed.append(e)
    out = fixed
    extra_parts = list(extra.get("extra_parts", []))
    # levels: part (centred capitals + bold subtitle) > chapter > lettered > numbered
    res = []
    pending_part = None
    open_ch = open_letter = False
    for i, e in enumerate(out):
        t = e["t"]
        if re.search(r"\bPARTIE\b", t) and not e["target"]:
            pending_part = dict(number=t.title().replace("Ème", "ème").replace("Deuxieme", "Deuxième"), title=None)
            continue
        if pending_part is not None and pending_part["title"] is None and not e["target"]:
            pending_part["title"] = t
            continue
        if pending_part is not None and e["target"]:
            res.append(dict(type="part", number=pending_part["number"], title=pending_part["title"] or pending_part["number"], pdf_page=e["target"], parent_rank=0))
            pending_part = None; open_ch = open_letter = False
        if e["target"] and extra_parts and e["target"] >= extra_parts[0][2]:
            name, ppage, _ = extra_parts.pop(0)
            res.append(dict(type="part", number="", title=name, pdf_page=ppage))
            open_ch = open_letter = False
        m_ch = re.match(r"^Chapitre\s+([IVXL]+)\.?\s*(.*)$", t)
        m_l = re.match(r"^([A-L])\s*\.\s*(.*)$", t)
        m_n = re.match(r"^(\d{1,2})\s*\.\s*(.*)$", t)
        if not e["target"]:
            continue
        if m_ch:
            res.append(dict(type="chapter", number=f"Chapitre {m_ch.group(1)}", title=m_ch.group(2) or t, pdf_page=e["target"], rank=2)); open_ch = True; open_letter = False
        elif m_l:
            res.append(dict(type="letter", number=m_l.group(1) + ".", title=m_l.group(2), pdf_page=e["target"], rank=3)); open_letter = True
        elif m_n:
            res.append(dict(type="number", number=m_n.group(1) + ".", title=m_n.group(2), pdf_page=e["target"], rank=4))
        else:
            if re.search(r"notions pr|n\s*t.*ions|^o ions", t, re.I):
                t = "Notions préliminaires"
            res.append(dict(type="front", number="", title=t, pdf_page=e["target"], rank=1)); open_ch = open_letter = False
        res[-1]["toc_line"] = e
    # depth from the ranks of the open ancestors
    final = []
    stack = []      # (rank, level)
    for r in res:
        rank = {"part": 1, "front": 1, "chapter": 2, "letter": 3, "number": 4}[r["type"]]
        while stack and stack[-1][0] >= rank:
            stack.pop()
        level = (stack[-1][1] + 1) if stack else 1
        stack.append((rank, level))
        typ = {"part": "part", "front": "front_matter" if r["pdf_page"] < 300 else "index", "chapter": "chapter"}.get(r["type"])
        if typ is None:
            typ = TYPE_BY_LEVEL.get(level, "subsubsection") if level > 1 else "chapter"
        final.append(dict(level=level, type=typ, number=r["number"], title=C.clean(r["title"]), pdf_page=r["pdf_page"], half="", y=None,
                          printed=None, located="page", toc_line=r.get("toc_line")))
    return final


def outline_file(code, recs, page_by_printed):
    out = []
    for line in open(os.path.join(C.OUTLINES, f"{code}.tsv" if os.path.exists(os.path.join(C.OUTLINES, f"{code}.tsv")) else f"{code}.skeleton.tsv"), encoding="utf-8"):
        if not line.strip() or line.startswith("#"):
            continue
        p = line.rstrip("\n").split("\t") + [""] * 6
        rec = page_by_printed.get(p[4].strip())
        out.append(dict(level=int(p[0]), type=p[1], number=p[2], title=C.clean(p[3]), printed=p[4].strip(),
                        pdf_page=rec["pdf_page"] if rec else None, half=rec["half"] if rec else "", y=None, located="page"))
    return out


def locate_heading(t, recs_by_key, max_pages=1):
    """Find the heading of topic t on its first page (or the next): returns (rec, line) or None."""
    key = (t["pdf_page"], t["half"])
    if key not in recs_by_key:
        return None
    rec = recs_by_key[key]
    cands = [rec]
    nxt = recs_by_key.get(("next", key))
    if nxt and max_pages > 1:
        cands.append(nxt)
    target = C.fold(t["title"])
    if len(target) < 3:
        return None
    best = None
    for r in cands:
        med = median([l["s"] for l in r["lines"]], 1)
        ls = r["lines"]
        for i, l in enumerate(ls):
            text = re.sub(r"^\s*[\dIVX]+(\.\d+)*\s*[.\-–|]?\s*", "", l["t"])
            for cand_text in (text, text + " " + (ls[i + 1]["t"] if i + 1 < len(ls) else "")):
                ft = C.fold(cand_text)
                if not ft:
                    continue
                s = difflib.SequenceMatcher(None, target, ft[:len(target) + 8]).ratio()
                if s >= 0.78:
                    score = s + (0.15 if l["s"] > med * 1.15 else 0) + (0.1 if l["f"] & 1 else 0)
                    if best is None or score > best[0]:
                        best = (score, r, l)
    return (best[1], best[2]) if best else None


LABEL = re.compile(r"^\s*(\d{1,2}(?:\s?[.,:]\s?\d{1,2}){0,2})(?:\.|\s|\|)\s*\|?\s*(.{3,})$")


def scan_headings(chapter, recs_range):
    """Numbered headings of one chapter, read in the body: large lines starting with 1. / 2.3 / 2.3.1."""
    found = []
    stack = []
    for r in recs_range:
        med = median([l["s"] for l in r["lines"]], 1)
        for l in r["lines"]:
            if l["s"] < med * 1.35 or len(l["t"]) > 95:
                continue
            m = LABEL.match(l["t"])
            if not m:
                continue
            nums = [int(x) for x in re.split(r"\s?[.,:]\s?", m.group(1)) if x]
            title = m.group(2).strip(" .|")
            if not re.match(r"^[«(A-Za-zÀ-ÿ’']", title) or len(re.sub(r"[^A-Za-zÀ-ÿ]", "", title)) < 3:
                continue
            exp = []
            if len(stack) < 3:
                exp.append(stack + [1])
            for k in range(len(stack), 0, -1):
                exp.append(stack[:k - 1] + [stack[k - 1] + 1])
            if not stack:
                exp = [[1]]
            choice = next((e for e in exp if e == nums), None)
            if choice is None:      # same depth and prefix as an expected label: OCR damaged the last digit
                choice = next((e for e in exp if len(e) == len(nums) and e[:-1] == nums[:-1] and abs(e[-1] - nums[-1]) <= 9), None)
            if choice is None and len(nums) > 1 and l["s"] >= med * 1.5 and re.match(r"^[A-ZÀ-Þ«]", title):
                choice = next((e for e in exp if len(e) == len(nums)), None)   # damaged prefix ('4.4' for '1.1') on a clear heading
            if choice is None:
                continue
            stack = choice
            found.append(dict(nums=choice, title=sentence_case(title), rec=r, line=l))
    return found


def sentence_case(t):
    letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
    if len(letters) >= 3 and letters.upper() == letters:
        t = t.lower()
        t = re.sub(r"^([^a-zà-ÿ]*)([a-zà-ÿ])", lambda m: m.group(1) + m.group(2).upper(), t)
    return C.clean(t)


def build_outline(db, code, recs, extra):
    kind = C.BOOKS[code]["outline"]
    recs_by_key = {(r["pdf_page"], r["half"]): r for r in recs}
    for a, b in zip(recs, recs[1:]):
        recs_by_key[("next", (a["pdf_page"], a["half"]))] = b
    page_by_printed = {}
    for r in recs:
        p = db.execute("select printed_page from pages where id=?", (r["page_id"],)).fetchone()[0]
        if p:
            page_by_printed[p] = r
    if kind == "bookmarks":
        items = outline_bookmarks(code, recs)
    elif kind == "linked_toc":
        items = outline_linked_toc(code, recs, extra)
    else:
        items = outline_file(code, recs, page_by_printed)
    # locate headings
    for t in items:
        if t["pdf_page"] is None:
            continue
        if t["located"] == "link" and t["y"] is not None:
            continue
        hit = locate_heading(t, recs_by_key)
        if hit:
            r, l = hit
            t["pdf_page"], t["half"], t["y"], t["located"] = r["pdf_page"], r["half"], max(0.0, l["b"][1] - 2), "heading"
            t["heading_line"] = l
    # numbered headings from the body, under each chapter of an outline file
    if extra.get("scan_headings"):
        order = {(r["pdf_page"], r["half"]): i for i, r in enumerate(recs)}
        new = []
        for i, t in enumerate(items):
            new.append(t)
            if t["type"] != "chapter" or t["pdf_page"] is None:
                continue
            start = order[(t["pdf_page"], t["half"])]
            nxt = next((u for u in items[i + 1:] if u["level"] <= t["level"] and u["pdf_page"]), None)
            end = order[(nxt["pdf_page"], nxt["half"])] if nxt else len(recs)
            for h in scan_headings(t, recs[start:end]):
                d = len(h["nums"])
                new.append(dict(level=t["level"] + d, type={1: "section", 2: "subsection", 3: "subsubsection"}[d],
                                number=".".join(map(str, h["nums"])) + ("." if d == 1 else ""), title=h["title"],
                                printed=None, pdf_page=h["rec"]["pdf_page"], half=h["rec"]["half"], y=max(0.0, h["line"]["b"][1] - 2),
                                located="heading", heading_line=h["line"]))
        items = new
    # insert as a tree
    stack = {}
    seq = 0
    for t in items:
        if t["pdf_page"] is None:
            print(f"  ! no page for outline entry {t['number']} {t['title']} (printed {t.get('printed')})")
            continue
        parent = None
        for lv in range(t["level"] - 1, 0, -1):
            if lv in stack:
                parent = stack[lv]; break
        path = " > ".join([x for x in [db.execute("select path from topics where id=?", (parent,)).fetchone()[0] if parent else None] if x] +
                          [((t["number"] + " ") if t["number"] and not t["number"].startswith(("Partie", "Chapitre", "Annexe")) else "") + t["title"]])
        pid = db.execute("select id from pages where pdf_page=? and pdf_half=?", (t["pdf_page"], t["half"] or "")).fetchone()
        if pid is None:
            continue
        printed = t.get("printed") or db.execute("select printed_page from pages where id=?", (pid[0],)).fetchone()[0]
        cur = db.execute("""insert into topics(parent_id,seq,depth,topic_type,number_label,title,path,printed_page,start_page_id,pdf_page,pdf_half,y,located,origin)
                            values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (parent, seq, t["level"], t["type"] if t["type"] in ("front_matter", "part", "chapter", "section", "subsection", "subsubsection", "appendix", "glossary", "index", "exercise_unit") else "other",
                          t["number"] or None, t["title"], path, printed, pid[0], t["pdf_page"], t["half"] or "", t["y"], t["located"], kind))
        t["id"] = cur.lastrowid
        stack[t["level"]] = cur.lastrowid
        for lv in [k for k in stack if k > t["level"]]:
            del stack[lv]
        seq += 1
    # end positions: start of the next topic at the same or a higher level
    rows = db.execute("""select t.id, t.depth, p.seq, coalesce(t.y,0) from topics t join pages p on p.id=t.start_page_id order by t.seq""").fetchall()
    last_page = db.execute("select id, pdf_page from pages order by seq desc limit 1").fetchone()
    for i, (tid, depth, pseq, y) in enumerate(rows):
        nxt = next((r for r in rows[i + 1:] if r[1] <= depth), None)
        if nxt:
            ep = db.execute("select id, pdf_page from pages where seq=?", (nxt[2],)).fetchone()
            # ends on the previous page when the next section starts at the top of its page
            if nxt[3] < 60 and nxt[2] > pseq:
                ep = db.execute("select id, pdf_page from pages where seq=?", (nxt[2] - 1,)).fetchone()
                db.execute("update topics set end_page_id=?, end_pdf_page=?, end_y=null where id=?", (ep[0], ep[1], tid))
            else:
                db.execute("update topics set end_page_id=?, end_pdf_page=?, end_y=? where id=?", (ep[0], ep[1], nxt[3], tid))
        else:
            db.execute("update topics set end_page_id=?, end_pdf_page=? where id=?", (last_page[0], last_page[1], tid))
    return items


# ---------------------------------------------------------------- 4/5/6. lines, passages, examples
REMARK = re.compile(r"^(Remarques?|Rem\.|N\.\s?B\.|Attention|Approfondissement|Histoire|Hist\.|Note)\b", re.I)
DEFIN = re.compile(r"\b(On appelle|on nomme|est appelée?|se définit|désigne|Définition|est un mot|est une unité|sont des mots)\b", re.I)
TEST = re.compile(r"^(Test\b|Comment (distinguer|reconna[iî]tre|identifier)|Pour reconna[iî]tre|Manipulation|Méthode)", re.I)
LIST = re.compile(r"^([-–•●■▪]|\d°|[a-h]\)|\d+\)|\d+\s?°)\s*")
CITE = re.compile(r"\(([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ’'\-.]+(?:\s[A-ZÀ-ÖØ-Þa-zà-ÿ’'\-.]+){0,4}),\s*([^()]{2,80}?)(?:,\s*(\d{4}))?\)")


def build_text(db, code, recs, items):
    topics = db.execute("select t.id, p.seq, coalesce(t.y,0) from topics t join pages p on p.id=t.start_page_id order by p.seq, coalesce(t.y,0), t.depth").fetchall()
    starts = [((s, y), tid) for tid, s, y in topics]
    heading_lines = {id(t["heading_line"]) for t in items if t.get("heading_line") is not None}
    ti = -1
    lseq = 0
    pseq = 0
    para = []

    def flush():
        nonlocal para, pseq
        if not para:
            return
        txt = C.clean(" ".join(x[1]["t"] for x in para))
        txt = re.sub(r"(\w)- (\w)", r"\1\2", txt)                 # end-of-line hyphenation
        first = para[0][1]
        if para[0][3]:
            kind = "heading"
        elif all(x[1]["f"] & 2 for x in para) and C.BOOKS[code]["text"] != "ocr":
            kind = "example_block"
        elif REMARK.match(txt):
            kind = "remark"
        elif TEST.match(txt):
            kind = "test"
        elif LIST.match(txt):
            kind = "list"
        elif DEFIN.search(txt[:200]):
            kind = "definition"
        else:
            kind = "explanation"
        label = None
        m = REMARK.match(txt) or TEST.match(txt) or LIST.match(txt)
        if m:
            label = m.group(0).strip()[:30]
        pseq += 1
        db.execute("insert into passages(topic_id,page_id,seq,kind,label,text,y0,y1,first_line_id,last_line_id) values (?,?,?,?,?,?,?,?,?,?)",
                   (para[0][2], para[0][0], pseq, kind, label, txt, first["b"][1], para[-1][1]["b"][3], para[0][4], para[-1][4]))
        para = []

    for r in recs:
        med = median([l["s"] for l in r["lines"]], 1)
        lines = r["lines"]
        for l in lines:
            pos = (r["seq"], l["b"][1] + 1)
            while ti + 1 < len(starts) and starts[ti + 1][0] <= pos:
                ti += 1
            tid = starts[ti][1] if ti >= 0 else None
            lseq += 1
            sty = json.dumps(l.get("sp"), ensure_ascii=False) if l.get("sp") else None
            cur = db.execute("insert into lines(page_id,seq,topic_id,block,x0,y0,x1,y1,size,flags,text,styled) values (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (r["page_id"], lseq, tid, l.get("blk"), *l["b"], l["s"], l["f"], l["t"], sty))
            lid = cur.lastrowid
            is_head = id(l) in heading_lines
            if para:
                prev = para[-1][1]
                gap = l["b"][1] - prev["b"][3]
                if (para[-1][0] != r["page_id"] or para[-1][2] != tid or l.get("blk") != prev.get("blk") or gap > max(4, med * 0.9)
                        or is_head or para[-1][3] or LIST.match(l["t"]) or REMARK.match(l["t"]) or (l["f"] & 2) != (prev["f"] & 2)):
                    flush()
            para.append((r["page_id"], l, tid, is_head, lid))
        flush()
    # examples: italic spans of the text layer (Petit bon usage, Précis)
    n_ex = 0
    if C.BOOKS[code]["text"] != "ocr":
        rows = db.execute("select id, page_id, topic_id, styled, y0 from lines where styled is not null order by seq").fetchall()
        buf, meta = [], None
        def emit():
            nonlocal buf, meta, n_ex
            t = C.clean(" ".join(buf)).strip(" ,;")
            if len(t) >= 14 and " " in t and re.search(r"[a-zà-ÿ]{3}", t) and not t.isupper():
                pas = db.execute("select id from passages where first_line_id<=? and last_line_id>=?", (meta[0], meta[0])).fetchone()
                db.execute("insert into examples(passage_id,topic_id,page_id,text,citation,y) values (?,?,?,?,?,?)",
                           (pas[0] if pas else None, meta[2], meta[1], t, meta[4], meta[3])); n_ex += 1
            buf, meta = [], None
        for lid, pid, tid, sty, y in rows:
            spans = json.loads(sty)
            line_txt = "".join(s[0] for s in spans)
            for k, (txt, fl, size) in enumerate(spans):
                if fl & 2 and not fl & 1 or (fl & 2 and code == "pbu" and size >= 13):
                    if meta is None:
                        meta = [lid, pid, tid, y, None]
                    buf.append(txt)
                else:
                    if buf:
                        m = CITE.match(" ".join(s[0] for s in spans[k:k + 6]).strip())
                        if m:
                            meta[4] = m.group(0)
                        emit()
        if buf:
            emit()
    return n_ex


# ---------------------------------------------------------------- 7. references
def word_rects(line, start, end):
    """Boxes of the words of `line` covering characters [start, end) of the line text."""
    ws = line["w"]
    if not ws:
        return [line["b"]]
    out, pos = [], 0
    joined = " ".join(w[4] for w in ws)
    scale = len(joined) / max(1, len(line["t"]))
    s, e = start * scale, end * scale
    for w in ws:
        a, b = pos, pos + len(w[4])
        if b > s and a < e:
            out.append(w[:4])
        pos = b + 1
    if not out:
        return [line["b"]]
    return [[min(w[0] for w in out), min(w[1] for w in out), max(w[2] for w in out), max(w[3] for w in out)]]


def topic_at(db, page_id, y):
    r = db.execute("""select t.id from topics t join pages p on p.id=t.start_page_id, pages q
                      where q.id=? and (p.seq < q.seq or (p.seq = q.seq and coalesce(t.y,0) <= ?)) order by p.seq desc, coalesce(t.y,0) desc, t.depth desc limit 1""",
                   (page_id, y)).fetchone()
    return r[0] if r else None


def build_refs(db, code, recs, items, extra, ids):
    n = collections.Counter()
    page_by_printed = {p: (i, s) for i, p, s in db.execute("select id, printed_page, seq from pages where printed_page is not null")}
    chapter_by_number = {num: (tid, pid) for tid, num, pid in db.execute("select id, number_label, start_page_id from topics where number_label is not null")}

    def add(from_pid, raw, kind, box, to_pid, to_y=None, to_tid=None):
        if to_tid is None and to_pid is not None:
            to_tid = topic_at(db, to_pid, (to_y or 0) + 1)
        db.execute("""insert into source_refs(from_page_id,from_topic_id,raw_text,ref_kind,x0,y0,x1,y1,to_topic_id,to_page_id,to_y,resolved)
                      values (?,?,?,?,?,?,?,?,?,?,?,?)""", (from_pid, topic_at(db, from_pid, box[1]), raw, kind, *box, to_tid, to_pid, to_y, 1 if to_pid else 0))
        n[kind] += 1

    # a) links already in the PDF
    doc = pymupdf.open(C.book_pdf(code))
    if C.BOOKS[code]["text"] != "ocr":
        for r in recs:
            page = doc[r["pdf_page"] - 1]
            for l in page.get_links():
                if l.get("kind") != pymupdf.LINK_GOTO or l.get("page", -1) < 0:
                    continue
                rect = l["from"]
                raw = C.clean(page.get_textbox(rect))[:200] or "(lien)"
                tp = l["page"] + 1
                to = db.execute("select id from pages where pdf_page=? order by seq limit 1", (tp,)).fetchone()
                y = float(l["to"].y) if l.get("to") is not None else None
                add(r["page_id"], raw, "pdf_link", [rect.x0, rect.y0, rect.x1, rect.y1], to[0] if to else None, y)
    # b) printed cross-references in the text
    toc_keys = set(extra.get("toc_pages", [])) | set(extra.get("index_pages", []))
    for r in recs:
        if (r["pdf_page"], r["half"]) in toc_keys:
            continue
        for l in r["lines"]:
            t = l["t"]
            for pat in extra.get("ref_patterns", []):
                if pat == "chapter_page":       # Enseignant: '(3.6 p. 188)', '(Annexe 1 p. 392)', 'p. 188'
                    for m in re.finditer(r"\(?\s*((?:\d\.\d)|(?:Annexe\s*\d))?\s*p\.\s*(\d{1,3})\s*\)?", t):
                        to = page_by_printed.get(m.group(2))
                        if to and ("(" in m.group(0) or m.group(1)):
                            add(r["page_id"], m.group(0).strip(), "see", word_rects(l, m.start(), m.end())[0], to[0])
                elif pat == "arrow_page":       # Étudiant: '» p. 326', '(> p. 326)'
                    for m in re.finditer(r"[»›>)]\s*p\.\s*(\d{1,3})|\(\s*p\.\s*(\d{1,3})\s*\)|\bp\.\s*(\d{1,3})\s*\)", t):
                        num = m.group(1) or m.group(2) or m.group(3)
                        to = page_by_printed.get(num)
                        if to:
                            add(r["page_id"], m.group(0).strip(), "see", word_rects(l, m.start(), m.end())[0], to[0])
                elif pat == "section":          # Précis: 'voir § 236' (paragraph numbers are not mapped to pages)
                    for m in re.finditer(r"§\s*(\d{1,3})", t):
                        add(r["page_id"], m.group(0), "see", word_rects(l, m.start(), m.end())[0], None)
    # c) lines of the printed table of contents -> the topic they name
    if extra.get("toc_pages") and C.BOOKS[code]["outline"] != "bookmarks":
        tops = db.execute("select id, number_label, title, printed_page, start_page_id, y from topics").fetchall()
        recmap = {(r["pdf_page"], r["half"]): r for r in recs}
        for key in extra["toc_pages"]:
            r = recmap.get(key)
            if not r:
                continue
            for l in r["lines"]:
                t = C.clean(l["t"])
                if len(t) < 4:
                    continue
                mpage = re.search(r"(\d{1,3})\s*$", t)
                title = re.sub(r"(\s*[.·•,…:;]\s*){2,}.*$", "", t)
                title = re.sub(r"^(CHAPITRE|Chapitre|PARTIE)\s*\w*\s*", "", title)
                title = re.sub(r"^\s*[\d.,:]+\s*", "", title).strip()
                if len(C.fold(title)) < 3:
                    continue
                best = None
                for tid, num, tt, pp, spid, ty in tops:
                    s = similar(title[:len(tt) + 6], tt)
                    if mpage and pp == mpage.group(1):
                        s += 0.2
                    if s >= 0.75 and (best is None or s > best[0]):
                        best = (s, tid, spid, ty)
                if best:
                    add(r["page_id"], t[:120], "toc", l["b"], best[2], best[3], best[1])
    return n


# ---------------------------------------------------------------- 8. index
def build_index(db, code, recs, extra):
    keys = set(extra.get("index_pages", []))
    if not keys:
        return 0
    page_by_printed = {p: i for i, p in db.execute("select id, printed_page from pages where printed_page is not null")}
    n = 0
    last_main = None
    for r in recs:
        if (r["pdf_page"], r["half"]) not in keys:
            continue
        xs = sorted(l["b"][0] for l in r["lines"])
        col_lefts = []
        for x in xs:
            if not col_lefts or x - col_lefts[-1] > 60:
                col_lefts.append(x)
        for l in r["lines"]:
            t = C.clean(l["t"])
            m = re.match(r"^(.*?[A-Za-zÀ-ÿ)»’'])\s*[,:;.]?\s*((?:\d{1,3}(?:\s*[-–]\s*\d{1,3})?\s*[,;.]?\s*)+)$", t)
            if not m:
                continue
            term = m.group(1).strip(" ,.;:-–")
            if len(term) < 2 or len(term) > 80:
                continue
            nums = re.findall(r"\d{1,3}", m.group(2))
            left = max([c for c in col_lefts if c <= l["b"][0] + 1] or [l["b"][0]])
            indented = l["b"][0] - left > 6
            parent = last_main if indented else None
            cur = db.execute("insert into index_entries(parent_id,term,raw,page_id) values (?,?,?,?)", (parent, term, t, r["page_id"]))
            eid = cur.lastrowid
            if not indented:
                last_main = eid
            # each number is a link target
            numstart = m.start(2)
            for nm in re.finditer(r"\d{1,3}", m.group(2)):
                pid = page_by_printed.get(nm.group(0))
                db.execute("insert into index_locations(entry_id,printed_page,page_id,topic_id) values (?,?,?,?)",
                           (eid, nm.group(0), pid, topic_at(db, pid, 1) if pid else None))
                if pid:
                    box = word_rects(l, numstart + nm.start(), numstart + nm.end())[0]
                    db.execute("""insert into source_refs(from_page_id,raw_text,ref_kind,x0,y0,x1,y1,to_page_id,to_topic_id,resolved)
                                  values (?,?,?,?,?,?,?,?,?,1)""", (r["page_id"], f"{term} {nm.group(0)}", "index", *box, pid, topic_at(db, pid, 1)))
            n += 1
    return n


# ---------------------------------------------------------------- main
def build(code):
    t0 = datetime.datetime.now()
    os.makedirs(os.path.dirname(C.book_db(code)), exist_ok=True)
    path = C.book_db(code)
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.executescript(open(os.path.join(HERE, "book_schema.sql"), encoding="utf-8").read())
    b = C.BOOKS[code]
    extra = EXTRA[code]
    recs = load_records(code)
    ids, rule = build_pages(db, code, recs)
    items = build_outline(db, code, recs, extra)
    n_ex = build_text(db, code, recs, items)
    refs = build_refs(db, code, recs, items, extra, ids)
    n_idx = build_index(db, code, recs, extra)
    srcs = collections.Counter(r["src"] for r in recs)
    text_origin = ", ".join(f"{k}: {v} pages" for k, v in srcs.items())
    db.execute("""insert into book values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (code, b["title"], b["short"], b["author"], b["publisher"], b["year"], b["kind"], b["audience"], b["layout"], b["file"],
                os.path.basename(C.output_pdf(code)), len(pymupdf.open(C.book_pdf(code))), text_origin, b["outline"], rule,
                datetime.datetime.now().isoformat(timespec="seconds"), None))
    # full-text search
    db.execute("insert into text_fts(kind, ref_id, title, text) select 'topic', id, path, title from topics")
    db.execute("insert into text_fts(kind, ref_id, title, text) select 'passage', p.id, t.path, p.text from passages p left join topics t on t.id=p.topic_id")
    db.commit()
    q = lambda s: db.execute(s).fetchone()[0]
    print(f"{code}: {q('select count(*) from pages')} pages, {q('select count(*) from topics')} topics "
          f"({q(chr(39).join(['select count(*) from topics where located=', 'heading', '']))} located at their heading), "
          f"{q('select count(*) from lines')} lines, {q('select count(*) from passages')} passages, {n_ex} examples, "
          f"refs {dict(refs)}, {n_idx} index entries; {rule}; {(datetime.datetime.now() - t0).seconds}s")
    db.close()


if __name__ == "__main__":
    codes = list(C.BOOKS) if sys.argv[1] == "all" else sys.argv[1:]
    for c in codes:
        build(c)
