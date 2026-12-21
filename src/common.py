"""Shared configuration: folders, the book registry, and small text helpers.

Every script imports this module. Paths can be overridden with environment variables:
  GRAMMAR_SOURCES (sources/), GRAMMAR_DATA (data/), GRAMMAR_OUTPUT (output/), GRAMMAR_WORK (work/), TESSDATA_DIR (tessdata/).
"""
import os, re, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.environ.get("GRAMMAR_SOURCES", os.path.join(ROOT, "sources"))
DATA = os.environ.get("GRAMMAR_DATA", os.path.join(ROOT, "data"))
OUTPUT = os.environ.get("GRAMMAR_OUTPUT", os.path.join(ROOT, "output"))
WORK = os.environ.get("GRAMMAR_WORK", os.path.join(ROOT, "work"))
TESSDATA = os.environ.get("TESSDATA_DIR", os.path.join(ROOT, "tessdata"))
OUTLINES = os.path.join(ROOT, "src", "outlines")
UNIFIED_DB = os.path.join(DATA, "grammar.db")

# One entry per book. `layout`: 'single' (one book page per PDF page) or 'spread' (two book pages side by side).
# `text`: 'native' (use the PDF's own text layer), 'ocr' (always OCR), 'auto' (native where its quality is good, OCR elsewhere).
# `outline`: where the book's table of contents comes from: 'bookmarks' (PDF outline), 'linked_toc' (a printed table of
#   contents whose lines are PDF links), 'outline_file' (src/outlines/<code>.tsv, read from the printed table of contents).
# `printed_offset`: printed page number = PDF page + offset (single layout); for spreads see `spread_first_printed`.
BOOKS = {
    "pbu": dict(
        file="Maurice Grevisse - Le Petit bon usage de la langue francaise.pdf",
        title="Le Petit bon usage de la langue française", short="Petit bon usage",
        author="Maurice Grevisse, Cédrick Fairon, Anne-Catherine Simon", publisher="De Boeck Supérieur", year=None,
        kind="reference_grammar", audience="general", layout="single", text="native", outline="bookmarks",
        printed_offset=None),
    "precis": dict(
        file="Grevisse - Précis de grammaire française - De Boeck-Duculot.pdf",
        title="Précis de grammaire française", short="Précis",
        author="Maurice Grevisse", publisher="De Boeck-Duculot", year=None,
        kind="school_grammar", audience="general", layout="single", text="native", outline="linked_toc",
        printed_offset=2, toc_pages=[314, 315, 316, 317, 318, 319], index_pages=list(range(306, 314))),
    "etudiant": dict(
        file="Le Grevisse de l'étudiant.pdf",
        title="Le Grevisse de l’étudiant. Grammaire graduelle du français", short="Grevisse de l’étudiant",
        author="Cécile Narjoux", publisher="De Boeck Supérieur", year=None,
        kind="reference_grammar", audience="CAPES / agrégation de Lettres", layout="spread", text="ocr",
        outline="outline_file"),
    "enseignant": dict(
        file="Le Grevisse de lÉnseignant.pdf",
        title="Le Grevisse de l’enseignant. Notions pour l’analyse grammaticale", short="Grevisse de l’enseignant",
        author="Jean-Christophe Pellat, Stéphanie Fonvielle", publisher="Magnard", year=None,
        kind="school_grammar", audience="teachers", layout="single", text="ocr", outline="outline_file",
        printed_offset=-2),
}


def book_pdf(code):
    return os.path.join(SOURCES, BOOKS[code]["file"])


def book_db(code):
    return os.path.join(DATA, "books", f"{code}.db")


def ocr_path(code):
    return os.path.join(WORK, "ocr", f"{code}.jsonl")


def output_pdf(code):
    return os.path.join(OUTPUT, f"{code}.pdf")


def clean(s):
    """Normalise whitespace and typographic quirks in extracted text, keep accents."""
    s = (s or "").replace("\xa0", " ").replace("\u202f", " ").replace("\u2019", "’").replace("'", "’")
    s = s.replace("\ufb01", "fi").replace("\ufb02", "fl").replace("\u00ad", "")
    return re.sub(r"[ \t]+", " ", s).strip()


def fold(s):
    """Accent- and case-insensitive key for matching ('Déterminants' -> 'determinants')."""
    s = clean(s).lower().replace("œ", "oe").replace("æ", "ae")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[’'`]", "'", s)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' -]", " ", s)).strip()


def pdf_anchor(code, pdf_page, y=None):
    """A URL fragment that opens the output PDF at a page (most viewers honour #page=, some also #page=&view=FitH,top)."""
    base = f"{code}.pdf#page={pdf_page}"
    return base + (f"&view=FitH,{int(y)}" if y is not None else "")
