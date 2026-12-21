"""Text of every book page, with line and word boxes, from the PDF's own text layer or from Tesseract OCR.

Usage: python3 src/ocr_book.py <book-code|all> [--force-ocr] [--jobs N] [--dpi 300] [--pages 1-40]

Writes work/ocr/<code>.jsonl, one JSON record per BOOK page (a double-page spread gives two records, half 'L' and 'R').
Coordinates are PDF points in the page as displayed (rotation applied), origin top-left, for the whole PDF page
(a right-hand half keeps x values in the right half). Record:
  {pdf_page, half, src: 'native'|'ocr', quality, w, h, box: [x0,y0,x1,y1] of the book page,
   lines: [{b: [x0,y0,x1,y1], t: text, s: size_pt, f: flags (1 bold, 2 italic), blk: block id,
            w: [[x0,y0,x1,y1,text,conf], ...]}]}
Resumable: pages already in the file are skipped. The order of records in the file is not significant.
"""
import sys, os, json, re, time, argparse
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
WORDLIKE = re.compile(r"^[«(\[\"“]*[A-Za-zÀ-ÖØ-öø-ÿŒœÆæ’'\-]+[.,;:!?»)\]\"”]*$")
VOWEL = re.compile(r"[aeiouyàâäéèêëîïôöùûüœæAEIOUYÀÂÉÈÊËÎÏÔÖÙÛÜŒ]")


def text_quality(text):
    """Share of tokens that look like words of a Latin-script language. Garbage OCR layers score well below 0.5."""
    toks = text.split()
    if not toks:
        return 0.0
    good = 0
    for t in toks:
        if re.fullmatch(r"[\d.,§°()\-–—:;/%]+", t):
            good += 1
        elif WORDLIKE.match(t) and (VOWEL.search(t) or len(t.strip("«»()[].,;:!?\"“”’'-")) <= 2):
            good += 1
    return good / len(toks)


def native_lines(page, clip=None):
    d = page.get_text("dict", clip=clip)
    words = page.get_text("words", clip=clip)          # (x0,y0,x1,y1,word,block,line,wordno)
    by_line = {}
    for w in words:
        by_line.setdefault((w[5], w[6]), []).append([round(w[0], 1), round(w[1], 1), round(w[2], 1), round(w[3], 1), w[4], 100])
    rot = page.rotation_matrix if page.rotation else None
    out = []
    for bi, b in enumerate(d["blocks"]):
        for li, l in enumerate(b.get("lines", [])):
            spans = [s for s in l["spans"] if s["text"].strip()]
            if not spans:
                continue
            t = C.clean("".join(s["text"] for s in l["spans"]))
            size = max(s["size"] for s in spans)
            flags = 0
            if all(s["flags"] & 16 or "Bold" in s["font"] for s in spans): flags |= 1
            if all(s["flags"] & 2 or "Ital" in s["font"] for s in spans): flags |= 2
            # spans with their own style, so examples in italics can be recovered later
            sp = [[C.clean(s["text"]), (1 if (s["flags"] & 16 or "Bold" in s["font"]) else 0) | (2 if (s["flags"] & 2 or "Ital" in s["font"]) else 0), round(s["size"], 1)] for s in l["spans"] if s["text"].strip()]
            bb = l["bbox"]
            if rot is not None:
                import pymupdf
                r = pymupdf.Rect(bb) * rot; bb = (r.x0, r.y0, r.x1, r.y1)
            out.append(dict(b=[round(v, 1) for v in bb], t=t, s=round(size, 1), f=flags, blk=bi, sp=sp, w=by_line.get((bi, li), [])))
    return out


def ocr_lines(img, scale, ox, oy):
    import pytesseract
    from pytesseract import Output
    cfg = (f"--tessdata-dir {C.TESSDATA} " if os.path.exists(os.path.join(C.TESSDATA, "fra.traineddata")) else "") + "--psm 3"
    d = pytesseract.image_to_data(img, lang="fra", config=cfg, output_type=Output.DICT)
    lines = {}
    for i, t in enumerate(d["text"]):
        t = t.strip()
        if not t or float(d["conf"][i]) < 0:
            continue
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        x0 = ox + d["left"][i] / scale; y0 = oy + d["top"][i] / scale
        x1 = x0 + d["width"][i] / scale; y1 = y0 + d["height"][i] / scale
        lines.setdefault(key, []).append([round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1), t, round(float(d["conf"][i]))])
    out = []
    for key in sorted(lines):
        ws = lines[key]
        b = [min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws)]
        hs = sorted(w[3] - w[1] for w in ws)
        out.append(dict(b=b, t=C.clean(" ".join(w[4] for w in ws)), s=round(hs[len(hs) // 2], 1), f=0, blk=key[0] * 100 + key[1], w=ws))
    return out


def halves(code, page):
    W, H = page.rect.width, page.rect.height
    if C.BOOKS[code]["layout"] == "spread" and W > H:
        return [("L", (0, 0, W / 2, H)), ("R", (W / 2, 0, W, H))]
    return [("", (0, 0, W, H))]


def process(args):
    code, pn, force, dpi = args
    import pymupdf
    from PIL import Image
    t0 = time.time()
    doc = pymupdf.open(C.book_pdf(code))
    page = doc[pn - 1]
    W, H = page.rect.width, page.rect.height
    mode = C.BOOKS[code]["text"]
    recs = []
    img = None
    for half, box in halves(code, page):
        use_native = False
        if mode in ("native", "auto") and not force:
            clip = None
            if half:      # clip is in unrotated coordinates
                clip = pymupdf.Rect(box) * page.derotation_matrix if page.rotation else pymupdf.Rect(box)
            lines = native_lines(page, clip)
            txt = "\n".join(l["t"] for l in lines)
            q = text_quality(txt)
            use_native = (mode == "native" and (q >= 0.6 or len(txt) < 40 and not page.get_images())) or (mode == "auto" and q >= 0.75 and len(txt) > 40)
        if use_native:
            recs.append(dict(pdf_page=pn, half=half, src="native", quality=round(q, 3), w=W, h=H, box=[round(v, 1) for v in box], lines=lines))
            continue
        if img is None:
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        sc = dpi / 72.0
        crop = img.crop(tuple(int(round(v * sc)) for v in box))
        lines = ocr_lines(crop, sc, box[0], box[1])
        q = text_quality("\n".join(l["t"] for l in lines))
        recs.append(dict(pdf_page=pn, half=half, src="ocr", quality=round(q, 3), w=W, h=H, box=[round(v, 1) for v in box], lines=lines))
    return pn, recs, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("--force-ocr", action="store_true", help="OCR even where the PDF has a usable text layer")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--pages", help="range such as 1-40 (PDF pages)")
    a = ap.parse_args()
    codes = list(C.BOOKS) if a.book == "all" else [a.book]
    import pymupdf
    for code in codes:
        out = C.ocr_path(code)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        done = set()
        if os.path.exists(out):
            done = {json.loads(l)["pdf_page"] for l in open(out, encoding="utf-8")}
        n = len(pymupdf.open(C.book_pdf(code)))
        lo, hi = (1, n)
        if a.pages:
            lo, hi = (int(x) for x in a.pages.split("-"))
        todo = [(code, pn, a.force_ocr, a.dpi) for pn in range(lo, min(hi, n) + 1) if pn not in done]
        print(f"{code}: {len(todo)} PDF pages to process ({len(done)} already done)", flush=True)
        t0 = time.time()
        with open(out, "a", encoding="utf-8") as f, Pool(a.jobs) as pool:
            for k, (pn, recs, dt) in enumerate(pool.imap_unordered(process, todo), 1):
                for r in recs:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
                if k % 20 == 0 or k == len(todo):
                    print(f"  {code} {k}/{len(todo)} (last p.{pn} {dt:.1f}s, {time.time() - t0:.0f}s elapsed)", flush=True)


if __name__ == "__main__":
    main()
