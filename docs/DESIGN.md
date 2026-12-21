# Design

Goal: a French grammar database in which parts of speech, syntactic functions, their definitions, examples and rules are organised as book-independent hierarchies, and every record traces back to the section of a reference book that supports it, precisely enough to open the PDF at that place.

This document covers, in order: the pipeline, the position model shared by every stage, OCR, the per-book databases, the enhanced PDFs, the unified data model (schema v3) and its concept hierarchies, the alignment of books to concepts, the GUI, and the known limits. Each section states the decisions taken and why.

## 1. Pipeline

```
sources/*.pdf ──ocr_book.py──▶ work/ocr/<book>.jsonl ──build_book_db.py──▶ data/books/<book>.db ──build_unified_db.py──▶ data/grammar.db ──▶ src/gui
                                       │                                  │
                                       └──────────────build_pdf.py────────┴──▶ output/<book>.pdf
```

| Script | Input | Output |
|---|---|---|
| `src/common.py` | | paths, the book registry (`BOOKS`: file, layout, text origin, outline origin, page-number rule), text helpers |
| `src/ocr_book.py` | source PDF | one JSON record per book page: lines with bounding boxes, font size, bold/italic flags, words with confidences |
| `src/build_book_db.py` | OCR records, outline files | `data/books/<book>.db` (`src/book_schema.sql`) |
| `src/build_pdf.py` | source PDF, OCR records, book database | `output/<book>.pdf` |
| `src/taxonomy.py` | | the four concept hierarchies, with definitions, examples, terms and `realized_by` links |
| `src/build_unified_db.py` | book databases, taxonomy | `data/grammar.db` (`schema.sql`) |
| `src/gui/server.py` | `data/grammar.db`, `output/*.pdf` | the browser GUI |

**Decision: two database levels.** Each book first gets its own database whose structure is the book's own (its outline, its numbering, its terminology). The unified database is rebuilt from these in seconds. Reason: the four books disagree on structure and terminology, and the book-level extraction is the slow, error-prone, book-specific part; keeping it separate means a fix to one book's parsing does not touch the others, and the unified model never has to guess at a book's layout.

**Decision: everything derived is reproducible and outside git.** `work/`, `data/`, `output/` and `sources/` are ignored: the books are copyrighted, and every derived file can be rebuilt from the sources with the scripts. What cannot be regenerated, the hand-checked outlines (`src/outlines/`) and the taxonomy, is in `src/`.

## 2. Position model

Every page-level record carries the same coordinates, so the GUI and the PDFs can point at the exact place:

| Field | Meaning |
|---|---|
| `pdf_page` | 1-based page of the PDF file (the same in the source and the output PDF: generated pages are only ever appended) |
| `pdf_half` | `''` for a normal page, `L`/`R` for the left/right book page of a scanned double-page spread |
| `printed_page` | the page number printed in the book, as text (books use roman numerals and unnumbered pages) |
| `y`, `y0`, `y1` | vertical position in PDF points from the top of the page *as displayed* (after rotation) |
| `x0..y1` on pages | where the book page sits inside the PDF page (a half of a spread) |

A topic (section) has a start (`pdf_page`, `pdf_half`, `y`) and an end (`end_pdf_page`, `end_y`: where the next section at the same or a higher level starts), plus `located` saying how precisely the start is known: `heading` (the heading line was found on the page), `link` (a bookmark gives the exact point), `page` (only the page is known).

**Decision: displayed-space coordinates.** The Grevisse de l'étudiant is stored with every page rotated 270°. All coordinates are kept in the rotated (displayed) space, the space the reader sees, and converted back with PyMuPDF's derotation matrix only where the PDF format needs it (link rectangles). Reason: one coordinate system everywhere, matching what a viewer shows.

**Decision: printed page numbers are text, derived per book.** Each book's mapping from reading position to printed page is checked against numbers actually read on the pages: the Précis is printed = PDF + 2 (199 of 206 detected numbers agree), the Enseignant printed = PDF − 2, the Étudiant printed = reading position − 1, and the Petit bon usage, an ebook, has no printed page numbers (it is cited by PDF page). The rule used is stored on each source (`printed_page_rule`).

## 3. OCR (`ocr_book.py`)

| Book | PDF | Text used |
|---|---|---|
| Petit bon usage | ebook (calibre), 1496 pages, existing bookmarks and links | its own text layer (1492 pages), Tesseract for 4 image pages |
| Précis | scanned, with an Adobe Paper Capture text layer | its own text layer (311 pages), Tesseract for 8 |
| Étudiant | 387 scanned double-page spreads, rotated 270°, with an unreadable text layer | Tesseract on each half (772 book pages) |
| Enseignant | 468 scanned pages, no text | Tesseract |

Decisions:
- **Native text when it is good enough.** A text-quality score (share of tokens that look like French words) is computed for each page's own text layer; at 0.6 or above it is used as is, because it is exact and carries font information. Below that, the page is rendered at 300 dpi and OCR'd with Tesseract (`fra`, page segmentation mode 3). Median quality after this: 0.93–0.98 per book.
- **Spreads are split into book pages before OCR**, so each half gets its own reading order, page number and records; a spread is two rows everywhere downstream.
- **Records keep geometry and typography**: each line has its bounding box, font size, bold/italic flags and its words with confidences. Font size finds headings; italics find examples in the Petit bon usage and Précis; the word boxes become the invisible text layer of the output PDF.
- **The fast French model** (`tessdata_fast/fra`) was used, being the one available locally. It handles body text well but garbles dot leaders in tables of contents, which is why the scanned books' outlines are not parsed from their tables of contents (section 4). Switching to `tessdata_best` only needs the file replaced in `tessdata/`.
- **Parallel and resumable**: pages are processed by a worker pool and appended to the JSONL file; a rerun skips pages already done. About 3 minutes for all four books on 7 workers.

## 4. Per-book databases (`build_book_db.py`, `src/book_schema.sql`)

Tables: `book`, `pages`, `topics` (the outline as a tree, with positions), `lines`, `passages`, `examples`, `source_refs`, `index_entries`, `index_locations`, and a full-text index.

### Outline: where each book's hierarchy comes from
| Book | Source of the outline | Result |
|---|---|---|
| Petit bon usage | the PDF's bookmarks (446 entries, 5 levels), each with an exact destination | 446 sections, all exact |
| Précis | the printed table of contents (pp. 314–318), whose page numbers are PDF links: titles are read from the text lines beside each link, levels from the numbering (Partie > Chapitre > A. > 1.) | 177 sections, 161 located at their heading |
| Étudiant | a hand-checked skeleton (front matter, 5 parts, 30 chapters, back matter, with printed pages), plus the numbered section headings (1., 1.1, 1.2.3) found in the body text | 304 sections, 300 located |
| Enseignant | the Sommaire, transcribed by hand from the page images into `src/outlines/enseignant.tsv` | 177 sections, 162 located |

Decisions:
- **Use the best structure the book offers, in this order: bookmarks, linked table of contents, printed table of contents, headings in the text.** Each has a different failure mode, and only the first two give exact positions for free.
- **Hand-checked outline files where OCR is not reliable enough.** The fast model turns the Étudiant's and Enseignant's tables of contents into noise around the dot leaders; a transcribed outline (a few hundred lines) is cheaper and more reliable than heuristics on that noise, and it is small enough to keep in git. The Précis's table of contents has a few OCR-damaged lines; these are corrected by a short, documented list (`toc_fixes` in `build_book_db.py`), including one wrong link in the book itself (Chapitre V points to p. 39 instead of p. 139).
- **Locating headings**: for each outline entry, the heading line is searched on the expected page and the next one, by fuzzy match (similarity ≥ 0.78, after folding accents and case) against lines whose size marks them as headings. When found, the section starts at that line (`located='heading'`); otherwise at the top of the page.
- **Étudiant heading scan**: lines at least 1.35× the median text height that start with a section number are accepted only if the number fits the chapter being read (the number sequence must be consistent), which rejects page headers, examples and numbered lists. Chapter ranges are end-exclusive so the next chapter's opening page is not counted twice.

### Text, passages, examples
- Lines are assigned to the section whose start precedes them (page, then `y`), so each section owns its text exactly, even when it starts mid-page.
- Lines are grouped into **passages** typed `heading`, `definition`, `remark`, `test`, `list`, `example_block`, `explanation`, by cues (font, "Remarque", "Définition", "Test", bullets, italics) — 54,797 passages in all.
- **Examples** are extracted from italic spans in the two books with a usable text layer (6,347 in the Petit bon usage, 3,351 in the Précis), with their literary citation when present (author, work). The scanned books have no font information from OCR, so their examples remain inside passages.

### Cross-references and index
- `source_refs` records every pointer in the book with its box on the page and, when resolved, the target section and position: `see` (printed cross-references: "➤ p. 141" in the Étudiant, "3.6 p. 188" in the Enseignant), `toc` (each line of a printed table of contents), `index` (each page number of the index), `pdf_link` (links already in the PDF).
- Each book's index is parsed into entries (with sub-entries) and locations, each resolved to a page and section.

| | Petit bon usage | Précis | Étudiant | Enseignant |
|---|---|---|---|---|
| table of contents lines linked | (bookmarks) | 181 | 474 | 161 |
| printed cross-references | (ebook links: 5,317) | 134, not resolved (§ numbers) | 1,617 | 158 |
| index locations | – | 397 | 3,077 | 813 |

## 5. Enhanced PDFs (`build_pdf.py`)

For each book, a copy in `output/` with:
1. **An invisible OCR text layer** on every page that was OCR'd: the old unreadable layer is removed first (redaction of text only, images and graphics untouched), then each OCR line is written as invisible text (render mode 3) word by word over the image, so search, selection and copy work. On rotated pages the text is written in displayed space and turned with the page rotation. The Étudiant output has 295,983 searchable words.
2. **Bookmarks** for the whole outline, each pointing at the heading.
3. **Links** for every resolved reference: table of contents lines, index page numbers, printed cross-references. Existing links (Petit bon usage, Précis) are kept.
4. **An appended linked table of contents** ("Table des matières (liens)") for books whose own table of contents has no links (Étudiant, Enseignant). It is appended at the end, not inserted, so that PDF page numbers, and therefore every stored position, stay valid. Page numbers are given where known.

Decisions: never reorder or insert pages (positions must stay valid between source and output); keep the original images untouched; use a Unicode font (Arial Unicode on macOS) so accented text in the layer is searchable.

## 6. Unified data model (`schema.sql`, v3)

The schema keeps the six layers of v2 and adds what the pipeline needs.

| Layer | Tables | Holds |
|---|---|---|
| A. Source | sources, pages, topics, passages, source_refs, index_entries/locations, glossary_entries | What each book says and where (section 2's position model on every row). Topics keep their book's own tree; `book_topic_id` points back to the per-book database. |
| B. Concept | concepts, concept_labels, concept_relations, topic_concepts, **concept_definitions**, **concept_examples** | The book-independent hierarchies, each book's terms for each notion, and the alignment of book sections to notions. |
| C. Rule | rules, rule_concepts, rule_passages, rule_steps, rule_relations, levels | Testable statements, linked to the passages that state them. |
| D. Material | citations, examples, example_spans, rule_examples, lexical_sets, paradigms | Examples with marked spans (the word that illustrates the notion), word lists, conjugation tables. |
| E. Exercise | exercises, parts, items, answers | Workbook structure (unused by the four current books). |
| F. Study | flashcards, decks, quizzes, learners, attempts | For a later study app. |

### v3 changes and why
- **Positions everywhere**: `pages` gain `seq`, the book-page box and `text_source`; `topics` gain `printed_page`, `pdf_page`, `pdf_half`, `y`, `end_pdf_page`, `end_y`, `located`, `path`; `passages` gain `y0`/`y1`; `examples` gain `source_id`, `topic_id`, `page_id`, `y`. Reason: any record can open the PDF at its place without joins through other tables.
- **`sources`** record the output PDF, the per-book database, how the outline was obtained and the printed-page rule, so each record's provenance is explicit.
- **`source_refs`** gain the kinds `toc`, `index`, `pdf_link`, the box of the reference and the target position.
- **Concepts** gain `tree`, `name_en`, `ord`, `depth`, `path`, `origin`, `status`.
- **`concept_relations`** gain `realized_by` (a function is realized by a class or a unit: the COD by a noun group, a pronoun, an infinitive, a completive clause) and `is_a`.
- **`topic_concepts`** gain the relations `defines` and `mentions`, a `score` and the `method` that proposed it.
- **`concept_definitions`** and **`concept_examples`**: several definitions and examples per concept, each either curated (written for the taxonomy) or extracted (from a book, with its position).

### The four concept hierarchies (`src/taxonomy.py`)
| Tree | Root | Top levels | Concepts |
|---|---|---|---|
| `pos` | Parties du discours | Mots variables (nom, déterminant, adjectif, pronom, verbe), Mots invariables (adverbe, préposition, conjonction, interjection), each subdivided (déterminant défini/indéfini/possessif…, pronom personnel/relatif…) | 65 |
| `verbcat` | Catégories du verbe | Modes, Temps, Voix, Aspect, Personne et nombre, Conjugaison | 26 |
| `unit` | Unités syntaxiques | Phrase (types and forms), Groupes (GN, GV, GAdj, GPrép…), Propositions (indépendante, principale, subordonnées relative / complétive / circonstancielle with their kinds) | 51 |
| `function` | Fonctions syntaxiques | Fonctions dans la phrase (sujet, prédicat, compléments du verbe, compléments de phrase), dans le groupe nominal (épithète, apposition, complément du nom…), dans les groupes adjectival et adverbial, éléments hors structure | 42 |

Each concept has a French name, an English name, a definition, alternative terms (each book's terminology), curated examples with the target word marked, and `realized_by` links.

Decisions:
- **Nature and function are separate trees.** A word class (*nature*) and its role in the sentence (*fonction*) are distinct in all four books; mixing them in one tree would force a noun group to be both a unit and a complement. The `realized_by` relation joins them: 103 links say which classes and units can fill each function.
- **Syntactic units are their own tree**, between classes and functions, because subordinate clauses and groups are both "things" (units) and fillers of functions.
- **Verb categories are separate from parts of speech**, because moods, tenses and voice are categories of one class, with their own large book chapters.
- **The taxonomy follows the modern school terminology** (as in the Étudiant and Enseignant: *complément de phrase*, *complétive*), with the older terms (*complément circonstanciel*, *conjonctive*) as alternative terms. Each book's own wording of a notion is stored as a label of that book, so no book's terminology is lost.
- **Concepts are written, not extracted.** A taxonomy induced from four differently organised outlines would inherit their inconsistencies; a curated taxonomy, aligned to the books, keeps one consistent hierarchy and records how each book departs from it.

## 7. Aligning books to concepts (`build_unified_db.py`)

1. Every book is copied in with its positions (new ids, `book_topic_id` kept).
2. The concepts, curated definitions and examples, and `realized_by` links are loaded.
3. **Alignment by title terms**: each section title is normalised (accents, case, plural, articles removed) and the concept terms it contains are found (longest, non-overlapping matches; single-word terms only from a safe list, so that "le nom" in "le complément du nom" is not read as the noun). Relation `same` when the whole title is the term, `narrower` when the title names an aspect of it ("Le féminin des noms"), `defines` for a "Définition"/"Généralités" section under a `same` section. Each book's wording of a `same` title becomes a label of that book.
4. **Index mentions**: each index entry naming a concept adds `mentions` for the sections its pages fall in.
5. **Evidence**, per concept and book: the book's definition (first definition-like passage of the `defines` or `same` section), the book's examples in aligned sections (up to 12), and passages worded as rules (agreement, spelling, word order, construction, usage cues; up to 40), stored as `draft` rules linked to their passage.

Results: 289 `same`, 428 `narrower`, 60 `defines`, 630 `mentions`; 245 book definitions, 1,629 book examples, 1,417 draft rules. 45 concepts have no aligned section, mostly finer subdivisions (individual tenses, kinds of circumstantial complement) that the books treat inside larger sections; they still have curated definitions and examples, and index mentions.

Decisions: every alignment is stored with `status='proposed'`, its `score` and `method`, so a reviewer can confirm or reject it without losing how it was made; nothing is merged across books — books are aligned to concepts, never to each other, so disagreements between books remain visible.

## 8. GUI (`src/gui/`)

A dependency-free web app, plus a PyQt5 desktop app with the same views. The web app: `server.py` (Python `http.server`) serves a JSON API over `data/grammar.db`, renders PDF pages as PNG (with the section highlighted) and serves the output PDFs with range requests so the browser's viewer opens them at a page.

- **Hiérarchies**: SVG tidy-tree diagram of the four trees (collapsible, counts of books per concept). A concept's panel shows its definition, sub-concepts, `realized_by` / realizes, curated examples with target words marked, each book's definition and examples (with page), the sections of each book that treat it, and draft rules. Every reference opens the section.
- **Livres**: the four outlines in one tree, filtered by book, title text, concept (including sub-concepts) or "linked to a concept", with coloured dots for the tree of the linked concept. A section shows its OCR text (typed passages with page breaks and cross-references) or its PDF page image, with page navigation and a link that opens the enhanced PDF at that page.
- **Search** over concept names and terms, section titles and passages (SQLite FTS5).

**Desktop version** (`desktop.py`, PyQt5): the same three views as native widgets — the diagram as a `QGraphicsScene` (same tidy-tree layout, Ctrl/⌘-wheel zoom), the panels as `QTextBrowser`s whose links (`concept:N`, `topic:N`) navigate inside the app, the outline as a `QTreeWidget`, and page images rendered directly with PyMuPDF. It imports the query functions of `server.py` rather than repeating them, so both interfaces always show the same data. It adds free paging through the book, zoom, and back/forward history.

Decision: no framework and no build step, so the GUI runs anywhere Python runs; URLs (`#concept/71`, `#topic/664`) are shareable and stable as long as the database is not rebuilt.

## 9. Sentence analysis (`src/analyze.py`)

A sentence typed in the GUI is parsed by spaCy (`fr_core_news_lg`, falling back to `_md` / `_sm`), which gives Universal Dependencies (UD) parts of speech, morphological features and dependency relations. `analyze.py` maps these to the notions of the four trees, so the diagram speaks the books' grammar rather than UD's:

| From spaCy | To | Examples |
|---|---|---|
| part of speech + features | nature (`pos`) | DET + PronType=Art + Definite=Def → article défini; PRON + PronType=Rel → pronom relatif; AUX as `cop` → verbe attributif |
| Mood, Tense, VerbForm, Voice, auxiliaries | verb categories (`verbcat`) | aux *avoir/être* (present) + participle → passé composé; `aux:pass` → voix passive; VerbForm=Part + *en* → gérondif |
| dependency relation, head, preposition | function (`function`) | nsubj → sujet; obj → COD; iobj or `obl:arg` with *à/de* → COI (COS when the verb also has a COD); `obl` with *par* after a passive → complément d'agent; amod → épithète; nmod → complément du nom; acl:relcl → complément de l'antécédent; advcl → CC, typed by its conjunction (*parce que* → cause, *quand* → temps, *si* → condition…) |
| subtrees | units (`unit`) | acl:relcl → subordonnée relative; ccomp + *que* → complétive conjonctive, + *si* → interrogative indirecte; advcl → circonstancielle (by conjunction) or participiale; noun + its dependents → groupe nominal; preposition + GN → groupe prépositionnel; the rest of a complex sentence → proposition principale |
| the whole sentence | phrase types | final ? / ! and the verb's mood → déclarative, interrogative, exclamative, injonctive; *ne… pas* → négative; `aux:pass` → passive; number of conjugated verbs → simple / complexe |

Decisions:
- **Map to the existing notions, never invent labels.** Every label in the diagram is a concept of `grammar.db`, so a click leads to its definition, examples and book sections; a UD relation with no school-grammar equivalent (case, mark, fixed) is shown with a plain French gloss and no link.
- **Every label carries its reason** (`why`: the UD tag, feature or rule that produced it), shown as a tooltip and in the word table, so a reader can tell a parser error from a mapping choice.
- **Small corrections where the French models are known to be weak**: an imperative read as an indicative (a sentence-initial finite verb without subject), *si* elided as *s'*, a reflexive pronoun tagged `expl:comp`.
- **Analysis is on demand and stateless**: nothing is stored; the web server loads spaCy lazily (one pipeline shared by its threads), so the rest of the GUI works without spaCy.

Known parser limits (large model, 2026): attachment of prepositional groups (*donner un livre à sa sœur* gives *à sa sœur* as complement of *livre*), some verbs read as nouns (*il ment*), and locative complements of *rester/aller* read as arguments (shown as COI). A transformer model (`fr_dep_news_trf`) would be more accurate at a much higher cost.

### 9.1 Questions to an LLM

`src/ask.py` sends one request per question to the Claude API: the system prompt holds the instructions and the full
list of notions (slug, name, tree), marked for prompt caching since it never changes; the user turn holds the sentence,
a compact text form of the spaCy analysis (telling the model it may be wrong) and the question. The response is
constrained by a JSON schema: `answer` (French Markdown, notions written `[[slug]]`) and `notions` (slug, reason), where
slug is an enum of the database's slugs, so every reference the model returns can be resolved. The GUI replaces
`[[slug]]` by a link to the notion, and lists for each cited notion the first section per book aligned with it
(`same`, `defines` or `narrower`), linked to the reference view. The model never sees the books' text, which keeps the
requests small and the copyrighted text local; the books are reached through the links. Earlier questions on the same
sentence are sent back as conversation history. A server-side fallback model answers if the main model declines.

## 10. Limits and next steps

- **OCR**: the fast French model; scanned books have no italics information, so their examples are not separated from passages. `tessdata_best` would improve both scanned books.
- **Outline coverage**: the Étudiant's deepest levels (1.2.3) are only partly found, and a few spurious section labels remain in long chapters; the Précis has 16 sections located only to their page.
- **The Précis's § numbers** (paragraph cross-references) are not mapped, so its 134 printed references are not linked.
- **The Petit bon usage has no printed page numbers**; it is cited by PDF page.
- **Alignments and rules are proposals**: term matching finds the obvious sections but not sections whose title does not name the notion; draft rules are extracted sentences and need review before being used to generate exercises.
- **Not yet loaded**: paradigms (conjugation tables), glossaries, exercises (none of the four books is a workbook), and the study layer.
- `tests/validate_model.py` and `pilot/` predate this pipeline (schema v2 / v1) and expect inputs in `work/` that the current pipeline does not produce; v3 only adds columns and tables, so the v2 queries remain valid.
