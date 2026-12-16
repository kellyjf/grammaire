# french-grammar-db

A source-agnostic data model for French grammar rules, built so that rules, examples, exercises, quizzes and flashcards can all trace back to the page of a book.
Any grammar reference (reference grammar, school grammar, workbook, conjugation manual) is meant to map into the same schema.

* [`schema.sql`](schema.sql): schema v2 (SQLite, 53 tables in six layers: source, concept, rule, material, exercise, study).
* [`docs/DESIGN.md`](docs/DESIGN.md): the layers, what each reference book maps to, and the evidence behind each design decision.
* [`tests/validate_model.py`](tests/validate_model.py): loads real content from four books into the schema and runs ten queries across them (all pass; integrity and foreign-key checks clean).
* [`src/ocr_spreads.py`](src/ocr_spreads.py), [`src/ocr_pages.py`](src/ocr_pages.py): Tesseract OCR for double-page spreads (split into left/right book pages) and for single pages.
* [`pilot/`](pilot): first-schema (v1) pilot that loaded one chapter of the Petit bon usage; the validation test reuses its output. Not yet ported to v2.

The books themselves, and everything derived from them, are **not** in this repository (see `.gitignore`).

## Setup
```
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt   # plus the tesseract binary
export TESSDATA_DIR=<folder with fra.traineddata>     # tessdata_best French model; omit to use the system default
mkdir -p pdf work
```

## Reproducing the validation
```
python3 src/ocr_spreads.py pdf/ex500.pdf 1 131 work/ex500.jsonl                 # workbook: spreads
python3 src/ocr_pages.py   pdf/enseignant.pdf 1 234 work/ens_a.jsonl             # teacher's grammar: single pages
python3 src/ocr_pages.py   pdf/enseignant.pdf 235 468 work/ens_b.jsonl
PBU_PDF=pdf/petit_bon_usage.pdf python3 pilot/pbu_load.py work/grammar_pilot.db 720 739
python3 pilot/pbu_curate.py work/grammar_pilot.db
python3 tests/validate_model.py                                                   # -> work/grammar_model_demo.db
```
OCR scripts are resumable. Timings on 2 cores: about 3 s per spread, 1.5 s per single page.

## Status
Schema v2 is validated on real content from the Petit bon usage, Grevisse de l'enseignant, Grevisse de l'étudiant and the 500 exercices B2 (24 of 47 data tables exercised).
Not yet done: parsing the full books, linking exercise answers from the corrigés, loading paradigms, word lists, glossary and index, and aligning every book's outline to the shared concepts.
