# french-grammar-db

A unified French grammar database built from four reference grammars, in which every record (part of speech, syntactic function, definition, example, rule) traces back to the section and page of the book it came from, with enough information to open the PDF at that point.

The pipeline:
1. **OCR** each PDF in `sources/` (or reuse its text layer when that is good enough).
2. **One database per book** (`data/books/<book>.db`), with the book's own hierarchy: parts, chapters, sections, subsections, each with its PDF page and vertical position, its text split into typed passages, its examples, cross-references and index.
3. **Enhanced PDFs** (`output/<book>.pdf`): searchable OCR text layer, bookmarks for the whole outline, and clickable cross-references ("➤ p. 141", "voir 3.6 p. 188", table of contents, index), plus a linked table of contents page for books that had none.
4. **A unified grammar database** (`data/grammar.db`): four concept hierarchies (parts of speech, verb categories, syntactic units, syntactic functions) with definitions, examples and references; every book section aligned to the concepts it treats.
5. **A GUI**, in the browser or as a PyQt5 desktop app: a clickable hierarchy diagram of the concepts, a filterable tree of every book's sections showing their OCR text or the PDF page, and a **sentence analyser** that diagrams a French sentence with spaCy and links every word, function, group and clause to its notion and from there to the book sections.

The design and every decision behind it are in [`docs/DESIGN.md`](docs/DESIGN.md).

## Layout
| Folder | Contents | In git |
|---|---|---|
| `src/` | all scripts, the concept taxonomy, hand-checked outlines (`src/outlines/`), the GUI (`src/gui/`) | yes |
| `schema.sql` | unified schema (v3) | yes |
| `docs/` | design document | yes |
| `sources/` | the source PDFs | no (copyrighted) |
| `work/` | OCR records, one JSON line per page (`work/ocr/<book>.jsonl`) | no |
| `data/` | per-book databases (`data/books/`) and the unified `data/grammar.db` | no |
| `output/` | enhanced PDFs | no |
| `tessdata/` | Tesseract French model (`fra.traineddata`) | no |
| `pilot/`, `tests/` | the schema v1 pilot and the v2 validation test (kept for reference) | yes |

The books, and everything derived from them, are not in the repository (see `.gitignore`); they are kept locally in `sources/`.

## Books
| Code | Book | Text | Outline from |
|---|---|---|---|
| `pbu` | Maurice Grevisse, *Le Petit bon usage de la langue française* | ebook text layer | the PDF's 446 bookmarks |
| `precis` | Grevisse, *Précis de grammaire française* (De Boeck-Duculot) | existing OCR text layer | the printed table of contents, whose page numbers are PDF links |
| `etudiant` | *Le Grevisse de l'étudiant* | OCR (scanned double-page spreads, rotated) | hand-checked skeleton (`src/outlines/etudiant.skeleton.tsv`) + section headings found in the text |
| `enseignant` | *Le Grevisse de l'enseignant* | OCR (scanned pages, no text) | hand-transcribed table of contents (`src/outlines/enseignant.tsv`) |

## Setup
```bash
python3 -m pip install -r requirements.txt
```
Tesseract itself (`brew install tesseract`), with the French model: put `fra.traineddata` in `tessdata/` (the scripts use that folder when it exists, or `$TESSDATA_DIR`). The `tessdata_fast` model was used; `tessdata_best` should give somewhat better OCR on the two scanned books.

Python 3.9+, standard library only besides PyMuPDF, pytesseract and Pillow (the browser GUI uses `http.server`); the desktop GUI also needs PyQt5, and the sentence analyser needs spaCy with its large French model:
```bash
python -m pip install spacy
```
```bash
python -m spacy download fr_core_news_lg
```
Run the GUIs with the Python that has spaCy (here the project's `.venv`) for the Phrase tab to work; the other tabs work without it.

## Running
```bash
python3 src/ocr_book.py all --jobs 7
```
```bash
python3 src/build_book_db.py all
```
```bash
python3 src/build_pdf.py all
```
```bash
python3 src/build_unified_db.py
```
```bash
python3 src/gui/server.py --port 8765
```
Then open http://localhost:8765. Or use the desktop version (PyQt5), which has the same views:
```bash
./grammaire
```
`./grammaire` runs `src/gui/desktop.py` with the project's `.venv` (create it with `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`). `desktop.py` started with another Python that lacks PyQt5 or PyMuPDF restarts itself with `.venv/bin/python`. Ctrl-C in the terminal quits it.

Each script also takes a single book code (`pbu`, `precis`, `etudiant`, `enseignant`).

Timings on an M2 Mac with 7 workers: OCR about 3 minutes for all four books (resumable: rerunning skips pages already done), book databases about 1 minute, PDFs about 2 minutes, unified database 3 seconds.

## What you get
| | Petit bon usage | Précis | Étudiant | Enseignant |
|---|---|---|---|---|
| PDF pages | 1496 | 319 | 387 spreads (772 book pages) | 468 |
| Outline sections | 446 | 177 | 304 | 177 |
| Located at their heading | 446 (bookmark) | 161 | 300 | 162 |
| Links in the output PDF (table of contents, index, cross-references) | 5330 (the ebook's own, kept) | 749 | 5472 | 1309 |
| Bookmarks | 446 | 177 | 305 | 178 |

Unified database: 184 concepts in four trees, 1104 book sections, 54,797 passages, 1,417 draft rules; 789 section-to-concept alignments plus 630 index mentions; 425 definitions (180 written for the taxonomy, 245 taken from the books) and 1,795 concept examples.

## GUI
* **Hiérarchies**: tidy-tree diagram of the four concept trees (toggle each tree, expand/collapse, English names). Clicking a concept shows its definition, sub-concepts, what realizes it (e.g. COD ← noun group, pronoun, infinitive, completive clause), examples with the target words marked, the books' own definitions and examples, and every book section that treats it, each linking to that section.
* **Livres**: the four books' outlines as one tree, filterable by book, title text, concept (with its sub-concepts) and "linked to a concept". A section opens on its OCR text (typed passages, page breaks) or on the PDF page with the section highlighted, and can open the enhanced PDF at that page.
* Global search over concepts, section titles and passages.

* **Phrase**: type a sentence; spaCy parses it and `src/analyze.py` maps the parse to the notions: arcs above the words carry the functions (sujet, COD, COI, épithète, CC cause…), labels under the words their nature (article défini, pronom relatif…) and verb form (indicatif, passé composé, voix passive…), brackets below the groups and clauses (groupe nominal, subordonnée relative, circonstancielle de cause, proposition principale…), and the sentence gets its type (déclarative, interrogative, négative, passive, simple/complexe). Everything is clickable and opens the notion with its definition, examples and book sections; a table lists each word with the reason for each label. Example: http://localhost:8765/#phrase/Je%20crois%20qu'il%20ment. The analysis is automatic: spaCy's parser makes mistakes (e.g. *ment* read as a noun, *à sa sœur* attached to *livre*), which the table's spaCy column helps to spot.

In the desktop app the main window is the grammar reference (the books: outline, OCR text, PDF page), opened at about 90% of the screen. Its toolbar launches the **Hiérarchies**, **Recherche** and **Phrase** windows (⌘1–⌘3). They open as separate windows (⌘0 brings back the reference, ⌘W closes a tool window), and their sizes and places are kept between sessions. Sections clicked anywhere open in the reference, and notions open in Hiérarchies. PDF pages are scaled to the space available (whole page, or page width) and re-scaled on resize; + and − zoom beyond that. The colour of a section in the book tree is the hierarchy of the main notion it treats (blue nature, purple verb, green units, orange function, black none), with a legend under the tree.

**Questions to Claude.** Each new sentence analysed in the Phrase window is checked by Claude (one billed call; `check_sentence = false` in the preferences turns it off): if it has errors, they are explained in the right-hand panel's Claude tab, with the corrected sentence and other formulations, each with a "remplacer dans la saisie" link that puts it in the entry box and analyses it. Above the diagram, a question box asks anything else about the sentence. Each answer lists the book sections it relies on first, then the notions in the hierarchies; the panel's Notion tab shows a notion clicked in the diagram. "Demander à Claude" sends the sentence, its spaCy analysis, the question and the list of the database's notions to the Claude API (`src/ask.py`, model `claude-opus-5-5`). The answer is shown in the window; the notions it cites (returned by the model as database slugs, through structured JSON output) become links to the notion and to the book sections aligned with it. Follow-up questions on the same sentence continue the conversation. It needs `pip install anthropic` and credentials: `api_key` in the preferences file (below), `ANTHROPIC_API_KEY`, or an `ant auth login` (Claude Console) sign-in; `GRAMMAR_LLM_MODEL` and `GRAMMAR_LLM_EFFORT` override the model and effort.

**Preferences and history.** `~/.config/grammaire/config.toml` (created with comments on first start, readable only by you, outside the repository; Fenêtres → Préférences… or ⌘, opens it) holds the Claude API key, model and effort, the database to open, the default section view (PDF or text), the page fit, English notion names, and history settings. `~/.config/grammaire/history.json` keeps recent searches, book-tree filters, sentences and questions (offered as completions as you type; "Phrases récentes ▾" in the Phrase window) and Claude's answers per sentence: analysing a sentence again shows its earlier answers without a new API call, and a new question continues that conversation. Fenêtres → Effacer l'historique clears it. `GRAMMAIRE_CONFIG_DIR` moves both files. Each question is a billed API call, and the answer, like the automatic analysis, should be checked against the books. From the command line: `python src/ask.py "<phrase>" "<question>"`.

The desktop app (`src/gui/desktop.py`) has the same views (Hiérarchies, Livres, Recherche, Phrase) and uses the same queries as the server. Besides, it can page through the whole book from any section (the page box), zoom the page image, and go back/forward between visited concepts and sections (⌘[ / ⌘]). "Ouvrir le PDF à cette page" opens the searchable PDF at the page in Skim (macOS), Evince or Okular when installed; otherwise in the default viewer, which on macOS (Preview) cannot be told a page.

## Status and known limits
See the end of [`docs/DESIGN.md`](docs/DESIGN.md). In short: the concept alignments are proposed by term matching and not yet reviewed; rules are extracted drafts; the Précis's § paragraph references are not resolved; OCR used the fast French model.
