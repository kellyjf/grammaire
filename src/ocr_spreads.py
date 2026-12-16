"""OCR double-page spreads: split each PDF page into left/right book pages. Usage: ocr_spreads.py <pdf> <first> <last> <out.jsonl> [dpi]   (resumable)"""
import sys, os, json, time, pymupdf, pytesseract
from PIL import Image
os.environ["OMP_THREAD_LIMIT"] = "1"
pdf, a, b, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
dpi = int(sys.argv[5]) if len(sys.argv) > 5 else 200
TD = os.environ.get("TESSDATA_DIR", "")                      # folder with fra.traineddata (tessdata_best); empty = system default
done = {json.loads(l)["pdf_page"] for l in open(out)} if os.path.exists(out) else set()
doc = pymupdf.open(pdf)
with open(out, "a") as f:
    for pn in range(a, min(b, len(doc)) + 1):
        if pn in done: continue
        t = time.time()
        pix = doc[pn - 1].get_pixmap(dpi=dpi); im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples); w = im.width // 2
        halves = {}
        for side, box in (("L", (0, 0, w, im.height)), ("R", (w, 0, im.width, im.height))):
            halves[side] = pytesseract.image_to_string(im.crop(box), lang="fra", config=(f"--tessdata-dir {TD} " if TD else "") + "--psm 3").strip()
        f.write(json.dumps({"pdf_page": pn, "dpi": dpi, "L": halves["L"], "R": halves["R"]}, ensure_ascii=False) + "\n"); f.flush()
        print(pn, f"{time.time()-t:.1f}s", flush=True)
