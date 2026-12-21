"""Searchable, navigable copy of each book: output/<code>.pdf

Usage: python3 src/build_pdf.py <book-code|all>

Needs work/ocr/<code>.jsonl (src/ocr_book.py) and data/books/<code>.db (src/build_book_db.py). For each book:
  1. OCR layer: on every page whose text came from Tesseract, any existing text layer (in the Grevisse de l'étudiant
     it is unreadable) is removed and the OCR words are written as invisible text over the image, word by word,
     so that search, selection and copy work. Pages with a good text layer of their own are left untouched.
  2. Bookmarks: the outline of the per-book database (parts, chapters, sections...), each pointing at the heading.
  3. Links: every resolved reference of the database becomes a link: cross-references printed in the text
     ('(3.6 p. 188)', '(› p. 326)'), the lines of the printed table of contents, the page numbers of the index.
  4. A generated table of contents with links ('Table des matières (liens)') is appended at the end of books whose
     own table of contents has no links, so the page numbering of the book is unchanged.
Links already present in the PDF (Petit bon usage, Précis) are kept.
"""
import sys, os, json, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import pymupdf

FONT_FILE = os.environ.get("TEXT_FONT") or next((f for f in (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf") if os.path.exists(f)), None)


def to_unrotated(page, rect):
    return pymupdf.Rect(rect) * page.derotation_matrix if page.rotation else pymupdf.Rect(rect)


def goto(page_index, page, y=None, x=0):
    d = {"kind": pymupdf.LINK_GOTO, "page": page_index, "zoom": 0}
    if y is not None and not page.rotation:
        d["to"] = pymupdf.Point(x, max(0, y - 4))
    return d


def add_text_layer(doc, recs, font):
    n_pages = n_words = 0
    for r in recs:
        if r["src"] != "ocr" or not r["lines"]:
            continue
        page = doc[r["pdf_page"] - 1]
        if r.get("_cleared") is None and page.get_text().strip():
            # remove an existing (unreadable) text layer, keep images and drawings
            page.add_redact_annot(page.rect * page.derotation_matrix if page.rotation else page.rect)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        for other in recs:                     # the other half of a spread must not clear this one's text again
            if other["pdf_page"] == r["pdf_page"]:
                other["_cleared"] = True
        n_pages += 1
        for l in r["lines"]:
            ws = l["w"]
            if not ws:
                continue
            h = max(1.0, (sum(w[3] - w[1] for w in ws) / len(ws)))
            base_y = max(w[3] for w in ws) - h * 0.18
            origin_d = pymupdf.Point(ws[0][0], base_y)
            origin = origin_d * page.derotation_matrix if page.rotation else origin_d
            tw = pymupdf.TextWriter(page.rect)
            for w in ws:
                t = w[4]
                tl = font.text_length(t, 1)
                width = w[2] - w[0]
                if tl <= 0 or width <= 0:
                    continue
                fs = max(1.5, min(width / tl, h * 1.25))
                p = pymupdf.Point(w[0], base_y)
                if page.rotation:
                    p = origin + (p - origin_d)
                tw.append(p, t, font=font, fontsize=fs)
                n_words += 1
            kw = {"morph": (origin, pymupdf.Matrix(page.rotation))} if page.rotation else {}
            tw.write_text(page, render_mode=3, **kw)
    return n_pages, n_words


def build_toc(doc, db):
    rows = db.execute("""select t.depth, coalesce(case when t.number_label like 'Partie%' or t.number_label like 'Chapitre%' or t.number_label like 'Annexe%'
                                then t.number_label || ' – ' else t.number_label || ' ' end, '') || t.title,
                                t.pdf_page, t.y, p.x0 from topics t join pages p on p.id=t.start_page_id order by t.seq""").fetchall()
    toc, prev = [], 0
    for depth, title, pdf_page, y, x0 in rows:
        level = min(depth, prev + 1)
        page = doc[pdf_page - 1]
        toc.append([level, title.strip(), pdf_page, goto(pdf_page - 1, page, y, x0)])
        prev = level
    return toc


def add_links(doc, db, code):
    n = 0
    rows = db.execute("""select r.ref_kind, fp.pdf_page, r.x0, r.y0, r.x1, r.y1, tp.pdf_page, coalesce(r.to_y, t.y), tp.x0
                         from source_refs r join pages fp on fp.id=r.from_page_id join pages tp on tp.id=r.to_page_id
                         left join topics t on t.id=r.to_topic_id
                         where r.resolved=1 and r.ref_kind != 'pdf_link' and r.x0 is not null""").fetchall()
    for kind, fpg, x0, y0, x1, y1, tpg, ty, tx in rows:
        page = doc[fpg - 1]
        rect = to_unrotated(page, (x0 - 0.5, y0 - 0.5, x1 + 0.5, y1 + 0.5))
        if rect.is_empty:
            continue
        d = goto(tpg - 1, doc[tpg - 1], ty if kind in ("toc", "see") else None, tx or 0)
        d["from"] = rect
        page.insert_link(d)
        n += 1
    return n


def append_linked_toc(doc, db, font, title="Table des matières (liens)"):
    """A generated table of contents with page numbers and links, appended after the last page."""
    rows = db.execute("""select t.depth, t.number_label, t.title, t.printed_page, t.pdf_page, t.y, p.x0
                         from topics t join pages p on p.id=t.start_page_id order by t.seq""").fetchall()
    sizes = sorted((p.rect.width, p.rect.height) for p in doc if p.rect.width < p.rect.height)
    W, H = sizes[len(sizes) // 2] if sizes else (420, 595)
    margin, top, lh = 36, 60, 11.5
    first = len(doc)
    page = None
    y = 0
    for depth, num, t, printed, pdf_page, ty, tx in rows:
        if page is None or y > H - margin:
            page = doc.new_page(width=W, height=H)
            page.insert_text((margin, 36), title + ("" if len(doc) - 1 == first else " (suite)"), fontsize=13, fontname="helv", color=(0.1, 0.2, 0.5))
            y = top
        fs = 9 if depth <= 2 else 8
        indent = margin + 10 * (depth - 1)
        label = (f"{num} " if num and not num.startswith(("Partie", "Chapitre", "Annexe")) else (f"{num} – " if num else "")) + t
        maxw = W - margin - indent - 30
        while font.text_length(label, fs) > maxw and len(label) > 8:
            label = label[:-2]
        if font.text_length(label, fs) > maxw:
            pass
        tw = pymupdf.TextWriter(page.rect)
        tw.append((indent, y), label, font=font, fontsize=fs)
        pn = printed or str(pdf_page)
        tw.append((W - margin - font.text_length(pn, fs), y), pn, font=font, fontsize=fs)
        tw.write_text(page, color=(0.05, 0.05, 0.05) if depth > 2 else (0.1, 0.2, 0.5))
        d = goto(pdf_page - 1, doc[pdf_page - 1], ty, tx or 0)
        d["from"] = pymupdf.Rect(indent, y - fs, W - margin, y + 2.5)
        page.insert_link(d)
        y += lh + (3 if depth <= 1 else 0)
    return first + 1


def build(code):
    db = sqlite3.connect(C.book_db(code))
    recs = [json.loads(l) for l in open(C.ocr_path(code), encoding="utf-8")]
    recs.sort(key=lambda r: (r["pdf_page"], r["half"]))
    doc = pymupdf.open(C.book_pdf(code))
    font = pymupdf.Font(fontfile=FONT_FILE) if FONT_FILE else pymupdf.Font("helv")
    n_pages, n_words = add_text_layer(doc, recs, font)
    toc = build_toc(doc, db)
    n_links = add_links(doc, db, code)
    appended = None
    if C.BOOKS[code]["outline"] == "outline_file":
        appended = append_linked_toc(doc, db, font)
        toc.append([1, "Table des matières (liens)", appended, {"kind": pymupdf.LINK_GOTO, "page": appended - 1, "zoom": 0}])
    doc.set_toc(toc)
    b = C.BOOKS[code]
    doc.set_metadata(dict(doc.metadata or {}, title=b["title"], author=b["author"] or "",
                          subject="Copie consultable : couche OCR, signets, renvois et table des matières avec liens (french-grammar-db)"))
    os.makedirs(C.OUTPUT, exist_ok=True)
    doc.subset_fonts()
    doc.save(C.output_pdf(code), garbage=3, deflate=True)
    print(f"{code}: text layer on {n_pages} pages ({n_words} words), {len(toc)} bookmarks, {n_links} links added"
          + (f", linked table of contents appended at PDF page {appended}" if appended else "")
          + f" -> {C.output_pdf(code)} ({os.path.getsize(C.output_pdf(code)) // 1024 // 1024} MB)")


if __name__ == "__main__":
    for c in (list(C.BOOKS) if sys.argv[1] == "all" else sys.argv[1:]):
        build(c)
