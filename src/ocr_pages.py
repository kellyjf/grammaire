"""OCR single pages. Usage: ocr_pages.py <pdf> <first> <last> <out.jsonl> [dpi]  (resumable)"""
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
        pix = doc[pn - 1].get_pixmap(dpi=dpi); im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        t = pytesseract.image_to_string(im, lang="fra", config=(f"--tessdata-dir {TD} " if TD else "") + "--psm 3").strip()
        f.write(json.dumps({"pdf_page": pn, "dpi": dpi, "text": t}, ensure_ascii=False) + "\n"); f.flush(); print(pn, flush=True)
