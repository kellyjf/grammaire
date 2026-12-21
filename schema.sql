-- Grammar knowledge base, schema v3 (v2 + positions in the PDFs, concept trees, definitions, references; see docs/DESIGN.md). Designed so that ANY grammar reference (reference grammar, school grammar, workbook,
-- conjugation manual) can be mapped into it without changing the tables:
--   A. source layer      what the book says, where (sources, pages, topics, passages, source_refs, index, glossary)
--   B. concept layer     a book-independent vocabulary of grammar notions, with each book's own terms attached
--   C. rule layer        atomic, testable statements, each traced to passages that support (or qualify, or contradict) them
--   D. material layer    examples (with annotated spans), word lists, paradigms
--   E. exercise layer    workbook-style exercises with parts, items, answers
--   F. study layer       flashcards, decks, quizzes; optional learner activity
-- Rows that someone wrote (rather than copied from a book) say so in `origin`, and have a review `status`.
PRAGMA foreign_keys = ON;

CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO schema_meta VALUES ('schema_version','3');

-- ============ A. SOURCE LAYER ============
CREATE TABLE sources (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, title TEXT NOT NULL, author TEXT, publisher TEXT, year INTEGER, edition TEXT,
  language TEXT NOT NULL DEFAULT 'fr',
  source_kind TEXT NOT NULL CHECK (source_kind IN ('reference_grammar','school_grammar','workbook','conjugation_manual','difficulties_dictionary','thesaurus','other')),
  audience TEXT,                      -- 'general', 'teachers', 'CAPES/agrégation', 'B2 learners' ...
  pdf_filename TEXT, pdf_pages INTEGER, text_origin TEXT NOT NULL, notes TEXT,
  short_title TEXT, layout TEXT, output_pdf TEXT, book_db TEXT, outline_origin TEXT, printed_page_rule TEXT);   -- v3: where the searchable PDF and the per-book database are
CREATE TABLE pages (                  -- one row per BOOK page (a double-page spread is two rows: pdf_half 'L' and 'R')
  id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), pdf_page INTEGER NOT NULL, pdf_half TEXT NOT NULL DEFAULT '' CHECK (pdf_half IN ('','L','R')),
  printed_page TEXT,                  -- as printed (may be roman, or differ from pdf_page)
  running_header TEXT, is_body INTEGER NOT NULL DEFAULT 1,
  text_quality TEXT NOT NULL DEFAULT 'clean' CHECK (text_quality IN ('clean','ocr','ocr_noisy','none')),
  text_raw TEXT NOT NULL,
  seq INTEGER, x0 REAL, y0 REAL, x1 REAL, y1 REAL, text_source TEXT,   -- v3: reading order, the book page inside the PDF page (points), 'native' | 'ocr'
  UNIQUE (source_id, pdf_page, pdf_half));
CREATE TABLE topics (                 -- each book's own table of contents, as a tree
  id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), parent_id INTEGER REFERENCES topics(id), seq INTEGER NOT NULL, depth INTEGER NOT NULL,
  topic_type TEXT NOT NULL DEFAULT 'section' CHECK (topic_type IN ('front_matter','part','chapter','section','subsection','subsubsection','appendix','glossary','index','exercise_unit','other')),
  number_label TEXT,                  -- '3.2.1', 'Chapitre 7', 'II.' exactly as printed
  title TEXT NOT NULL, start_page_id INTEGER REFERENCES pages(id), end_page_id INTEGER REFERENCES pages(id),
  path TEXT, printed_page TEXT, pdf_page INTEGER, pdf_half TEXT, y REAL, end_pdf_page INTEGER, end_y REAL,   -- v3: open the PDF at the heading
  located TEXT, book_topic_id INTEGER);          -- v3: 'heading' | 'link' | 'page'; id in the per-book database
CREATE TABLE passages (               -- units of source text, in reading order, under a topic
  id INTEGER PRIMARY KEY, topic_id INTEGER NOT NULL REFERENCES topics(id), page_id INTEGER NOT NULL REFERENCES pages(id), seq INTEGER NOT NULL,
  parent_passage_id INTEGER REFERENCES passages(id),     -- boxes nested in a passage
  kind TEXT NOT NULL CHECK (kind IN ('heading','definition','explanation','case','remark','warning','test','observation','list','table','note','example_block','bibliography','other')),
  label TEXT,                         -- '1°', 'Remarque', 'Attention', 'Test 2' ...
  heading TEXT, text TEXT NOT NULL, lang TEXT NOT NULL DEFAULT 'fr',
  y0 REAL, y1 REAL);                  -- v3: position on the page
CREATE TABLE source_refs (            -- the book's own pointers: margin notes ('➤ L'adverbe 3.6 p. 188'), 'voir §123', glossary asterisks
  id INTEGER PRIMARY KEY, from_passage_id INTEGER REFERENCES passages(id), from_topic_id INTEGER REFERENCES topics(id),
  raw_text TEXT NOT NULL, ref_kind TEXT NOT NULL DEFAULT 'see' CHECK (ref_kind IN ('see','see_also','contrast','prerequisite','glossary','exercise','toc','index','pdf_link')),
  to_topic_id INTEGER REFERENCES topics(id), to_page_id INTEGER REFERENCES pages(id), resolved INTEGER NOT NULL DEFAULT 0,
  from_page_id INTEGER REFERENCES pages(id), x0 REAL, y0 REAL, x1 REAL, y1 REAL, to_y REAL);   -- v3: where the reference is printed
CREATE TABLE index_entries (          -- the book's index of notions: term -> pages (a free map from words to topics)
  id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), parent_id INTEGER REFERENCES index_entries(id), term TEXT NOT NULL,
  raw TEXT, page_id INTEGER REFERENCES pages(id));   -- v3: the index line as printed, and the index page it is on
CREATE TABLE index_locations (entry_id INTEGER NOT NULL REFERENCES index_entries(id), page_id INTEGER REFERENCES pages(id), topic_id INTEGER REFERENCES topics(id), is_main INTEGER NOT NULL DEFAULT 0,
  printed_page TEXT);
CREATE TABLE glossary_entries (id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), term TEXT NOT NULL, definition TEXT NOT NULL, page_id INTEGER REFERENCES pages(id), concept_id INTEGER);

-- ============ B. CONCEPT LAYER (book-independent) ============
CREATE TABLE concepts (
  id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES concepts(id), slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('word_class','function','construction','mood_tense','phenomenon','unit','text_level','orthography','phonology','lexicon','other')),
  description TEXT,
  tree TEXT, name_en TEXT, ord INTEGER, depth INTEGER, path TEXT,   -- v3: hierarchy ('pos','verbcat','unit','function'), English name, order among siblings
  origin TEXT NOT NULL DEFAULT 'curated', status TEXT NOT NULL DEFAULT 'draft');
CREATE TABLE concept_labels (         -- each book's own name for the notion (terminology differs: conjonctive / complétive / essentielle)
  concept_id INTEGER NOT NULL REFERENCES concepts(id), label TEXT NOT NULL, source_id INTEGER REFERENCES sources(id),
  label_type TEXT NOT NULL DEFAULT 'source_term' CHECK (label_type IN ('preferred','alternative','source_term','abbreviation','traditional','rectified')),
  PRIMARY KEY (concept_id, label, source_id));
CREATE TABLE concept_relations (from_concept_id INTEGER NOT NULL REFERENCES concepts(id), to_concept_id INTEGER NOT NULL REFERENCES concepts(id),
  relation TEXT NOT NULL CHECK (relation IN ('related','contrasts_with','prerequisite','synonym','part_of','realized_by','is_a')), note TEXT, PRIMARY KEY (from_concept_id, to_concept_id, relation));   -- v3: realized_by links a function to the classes/units that fill it
CREATE TABLE topic_concepts (         -- alignment of a book's topic with the shared concepts, with how well they match
  topic_id INTEGER NOT NULL REFERENCES topics(id), concept_id INTEGER NOT NULL REFERENCES concepts(id),
  relation TEXT NOT NULL DEFAULT 'same' CHECK (relation IN ('same','broader','narrower','overlaps','defines','mentions')),
  status TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','confirmed','rejected')),
  score REAL, method TEXT,            -- v3: how the alignment was found ('title', 'parent', 'index') and how sure it is
  PRIMARY KEY (topic_id, concept_id));
CREATE TABLE concept_definitions (    -- v3: the project's own definition, and each book's definition passage, side by side
  id INTEGER PRIMARY KEY, concept_id INTEGER NOT NULL REFERENCES concepts(id), text TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('extracted','curated','generated')), source_id INTEGER REFERENCES sources(id),
  topic_id INTEGER REFERENCES topics(id), passage_id INTEGER REFERENCES passages(id), page_id INTEGER REFERENCES pages(id), y REAL);
CREATE TABLE concept_examples (       -- v3: examples attached to a concept (curated ones, and the books' own)
  concept_id INTEGER NOT NULL REFERENCES concepts(id), example_id INTEGER NOT NULL REFERENCES examples(id), ord INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (concept_id, example_id));

-- ============ C. RULE LAYER ============
CREATE TABLE levels (id INTEGER PRIMARY KEY, scheme TEXT NOT NULL, code TEXT NOT NULL, ord INTEGER NOT NULL, UNIQUE (scheme, code));   -- CEFR A1..C2, school years, 'CAPES' ...
CREATE TABLE rules (
  id INTEGER PRIMARY KEY, statement TEXT NOT NULL,                -- ONE testable assertion
  explanation TEXT, lang TEXT NOT NULL DEFAULT 'fr',
  rule_type TEXT NOT NULL CHECK (rule_type IN ('definition','classification','form','agreement','usage','word_order','construction','spelling','pronunciation','punctuation','variation','diagnostic','exception')),
  norm_status TEXT NOT NULL DEFAULT 'standard' CHECK (norm_status IN ('standard','tolerated','disputed','nonstandard','archaic')),   -- books differ and say so
  register TEXT, region TEXT,                                     -- 'familiar','literary' / 'Belgium','Québec'
  level_id INTEGER REFERENCES levels(id),
  origin TEXT NOT NULL CHECK (origin IN ('extracted','curated','generated')), status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed','rejected')), notes TEXT);
CREATE TABLE rule_concepts (rule_id INTEGER NOT NULL REFERENCES rules(id), concept_id INTEGER NOT NULL REFERENCES concepts(id), is_primary INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (rule_id, concept_id));
CREATE TABLE rule_passages (          -- provenance, and where books agree or differ
  rule_id INTEGER NOT NULL REFERENCES rules(id), passage_id INTEGER NOT NULL REFERENCES passages(id),
  support TEXT NOT NULL DEFAULT 'states' CHECK (support IN ('states','exemplifies','qualifies','disagrees')), PRIMARY KEY (rule_id, passage_id));
CREATE TABLE rule_steps (id INTEGER PRIMARY KEY, rule_id INTEGER NOT NULL REFERENCES rules(id), seq INTEGER NOT NULL, text TEXT NOT NULL, example_id INTEGER);   -- diagnostics: 'Test 1: supprimer le terme…'
CREATE TABLE rule_relations (from_rule_id INTEGER NOT NULL REFERENCES rules(id), to_rule_id INTEGER NOT NULL REFERENCES rules(id),
  relation TEXT NOT NULL CHECK (relation IN ('exception_of','prerequisite','contrasts_with','see_also','generalizes','overrides')), note TEXT, PRIMARY KEY (from_rule_id, to_rule_id, relation));

-- ============ D. MATERIAL LAYER ============
CREATE TABLE citations (id INTEGER PRIMARY KEY, author TEXT, work TEXT, year INTEGER, raw TEXT NOT NULL);
CREATE TABLE examples (
  id INTEGER PRIMARY KEY, passage_id INTEGER REFERENCES passages(id), text TEXT NOT NULL, lang TEXT NOT NULL DEFAULT 'fr',
  is_correct INTEGER NOT NULL DEFAULT 1, norm_status TEXT NOT NULL DEFAULT 'standard' CHECK (norm_status IN ('standard','tolerated','disputed','nonstandard','archaic')),
  register TEXT, region TEXT, corrected_example_id INTEGER REFERENCES examples(id),
  gloss TEXT,                         -- the book's own comment: 'Rapport de lieu.', '(= pour parler franchement)'
  citation_id INTEGER REFERENCES citations(id), origin TEXT NOT NULL DEFAULT 'extracted' CHECK (origin IN ('extracted','curated','generated')),
  source_id INTEGER REFERENCES sources(id), topic_id INTEGER REFERENCES topics(id), page_id INTEGER REFERENCES pages(id), y REAL);   -- v3: direct trace to the page
CREATE TABLE example_spans (          -- annotated parts: the tested word (cloze), the error, the correction, grammatical roles
  id INTEGER PRIMARY KEY, example_id INTEGER NOT NULL REFERENCES examples(id), start_char INTEGER NOT NULL, end_char INTEGER NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('target','trigger','error','correction','function','word_class','other')), label TEXT, concept_id INTEGER REFERENCES concepts(id), note TEXT);
CREATE TABLE rule_examples (rule_id INTEGER NOT NULL REFERENCES rules(id), example_id INTEGER NOT NULL REFERENCES examples(id),
  role TEXT NOT NULL DEFAULT 'illustrates' CHECK (role IN ('illustrates','counterexample','exception','minimal_pair')), PRIMARY KEY (rule_id, example_id, role));
CREATE TABLE lexical_sets (id INTEGER PRIMARY KEY, label TEXT NOT NULL, concept_id INTEGER REFERENCES concepts(id), rule_id INTEGER REFERENCES rules(id), passage_id INTEGER REFERENCES passages(id),
  set_type TEXT NOT NULL DEFAULT 'list' CHECK (set_type IN ('list','homophones','paronyms','verbs_by_construction','locutions')));
CREATE TABLE lexical_set_members (set_id INTEGER NOT NULL REFERENCES lexical_sets(id), form TEXT NOT NULL, lemma TEXT, pos TEXT, group_label TEXT, note TEXT, PRIMARY KEY (set_id, form));
CREATE TABLE paradigms (              -- a conjugation model, or any inflection table
  id INTEGER PRIMARY KEY, passage_id INTEGER REFERENCES passages(id), concept_id INTEGER REFERENCES concepts(id), lemma TEXT NOT NULL, pos TEXT NOT NULL DEFAULT 'verb', model_label TEXT, group_label TEXT, auxiliary TEXT);
CREATE TABLE paradigm_forms (id INTEGER PRIMARY KEY, paradigm_id INTEGER NOT NULL REFERENCES paradigms(id), mood TEXT, tense TEXT, person TEXT, number TEXT, gender TEXT, polarity TEXT, form TEXT NOT NULL, variant TEXT);
CREATE TABLE paradigm_members (paradigm_id INTEGER NOT NULL REFERENCES paradigms(id), lemma TEXT NOT NULL, note TEXT, PRIMARY KEY (paradigm_id, lemma));   -- verbs conjugated like this model

-- ============ E. EXERCISE LAYER ============
CREATE TABLE exercises (
  id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES sources(id), topic_id INTEGER REFERENCES topics(id), page_id INTEGER REFERENCES pages(id), answer_page_id INTEGER REFERENCES pages(id),
  number_label TEXT, title TEXT, instruction TEXT, level_id INTEGER REFERENCES levels(id), section_kind TEXT,   -- 'Observez', 'Entraînez-vous', 'Bilan'
  origin TEXT NOT NULL CHECK (origin IN ('book','generated')), status TEXT NOT NULL DEFAULT 'draft');
CREATE TABLE exercise_materials (id INTEGER PRIMARY KEY, exercise_id INTEGER NOT NULL REFERENCES exercises(id), seq INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('text','table','word_bank','model','image')), content TEXT NOT NULL);
CREATE TABLE exercise_parts (id INTEGER PRIMARY KEY, exercise_id INTEGER NOT NULL REFERENCES exercises(id), seq INTEGER NOT NULL, label TEXT, instruction TEXT,
  item_type TEXT NOT NULL CHECK (item_type IN ('multiple_choice','fill_blank','transform','error_spotting','matching','classify','rewrite','observe','free_production')));
CREATE TABLE exercise_items (id INTEGER PRIMARY KEY, part_id INTEGER NOT NULL REFERENCES exercise_parts(id), seq INTEGER NOT NULL, label TEXT, prompt TEXT NOT NULL,
  answer_mode TEXT NOT NULL DEFAULT 'exact' CHECK (answer_mode IN ('exact','any_of','all_of','free')), explanation TEXT, example_id INTEGER REFERENCES examples(id));
CREATE TABLE item_answers (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES exercise_items(id), answer TEXT NOT NULL, is_primary INTEGER NOT NULL DEFAULT 1, note TEXT, source_page_id INTEGER REFERENCES pages(id));
CREATE TABLE item_choices (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES exercise_items(id), seq INTEGER NOT NULL, text TEXT NOT NULL, is_correct INTEGER NOT NULL DEFAULT 0, feedback TEXT);
CREATE TABLE item_rules (item_id INTEGER NOT NULL REFERENCES exercise_items(id), rule_id INTEGER NOT NULL REFERENCES rules(id), PRIMARY KEY (item_id, rule_id));
CREATE TABLE exercise_concepts (exercise_id INTEGER NOT NULL REFERENCES exercises(id), concept_id INTEGER NOT NULL REFERENCES concepts(id), PRIMARY KEY (exercise_id, concept_id));

-- ============ F. STUDY LAYER ============
CREATE TABLE flashcards (
  id INTEGER PRIMARY KEY, card_type TEXT NOT NULL CHECK (card_type IN ('rule','cloze','paradigm','lexical','contrast','term')), front TEXT NOT NULL, back TEXT NOT NULL,
  rule_id INTEGER REFERENCES rules(id), example_id INTEGER REFERENCES examples(id), item_id INTEGER REFERENCES exercise_items(id), paradigm_form_id INTEGER REFERENCES paradigm_forms(id), glossary_id INTEGER REFERENCES glossary_entries(id),
  origin TEXT NOT NULL CHECK (origin IN ('derived','curated','generated')), status TEXT NOT NULL DEFAULT 'draft');
CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, concept_id INTEGER REFERENCES concepts(id), level_id INTEGER REFERENCES levels(id));
CREATE TABLE deck_cards (deck_id INTEGER NOT NULL REFERENCES decks(id), card_id INTEGER NOT NULL REFERENCES flashcards(id), PRIMARY KEY (deck_id, card_id));
CREATE TABLE quizzes (id INTEGER PRIMARY KEY, title TEXT NOT NULL, concept_id INTEGER REFERENCES concepts(id), level_id INTEGER REFERENCES levels(id));
CREATE TABLE quiz_items (quiz_id INTEGER NOT NULL REFERENCES quizzes(id), item_id INTEGER NOT NULL REFERENCES exercise_items(id), seq INTEGER NOT NULL, PRIMARY KEY (quiz_id, item_id));
-- optional learner activity (empty until an app uses the database)
CREATE TABLE learners (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE attempts (id INTEGER PRIMARY KEY, learner_id INTEGER NOT NULL REFERENCES learners(id), item_id INTEGER NOT NULL REFERENCES exercise_items(id), given TEXT, is_correct INTEGER, at TEXT NOT NULL);
CREATE TABLE card_reviews (id INTEGER PRIMARY KEY, learner_id INTEGER NOT NULL REFERENCES learners(id), card_id INTEGER NOT NULL REFERENCES flashcards(id), grade INTEGER NOT NULL, at TEXT NOT NULL, due TEXT, interval_days REAL, ease REAL);

-- ============ CROSS-CUTTING ============
CREATE TABLE xlinks (id INTEGER PRIMARY KEY, src_kind TEXT NOT NULL, src_id INTEGER NOT NULL, dst_kind TEXT NOT NULL, dst_id INTEGER NOT NULL, relation TEXT NOT NULL DEFAULT 'see_also');  -- to difficulties entries, nuance clusters ...
CREATE TABLE translations (tbl TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, lang TEXT NOT NULL, text TEXT NOT NULL, origin TEXT NOT NULL DEFAULT 'generated', PRIMARY KEY (tbl,row_id,field,lang));
CREATE TABLE review_log (id INTEGER PRIMARY KEY, tbl TEXT NOT NULL, row_id INTEGER NOT NULL, action TEXT NOT NULL, note TEXT, at TEXT NOT NULL);

CREATE UNIQUE INDEX ux_exercise ON exercises(source_id, topic_id, number_label);   -- numbering restarts in every unit of the workbook, so the unit is part of the key
CREATE INDEX ix_topics ON topics(source_id, parent_id); CREATE INDEX ix_passages ON passages(topic_id, seq); CREATE INDEX ix_refs ON source_refs(from_passage_id);
CREATE INDEX ix_topic_concepts ON topic_concepts(concept_id); CREATE INDEX ix_concept_parent ON concepts(parent_id, ord); CREATE INDEX ix_concept_defs ON concept_definitions(concept_id);
CREATE INDEX ix_pages_src ON pages(source_id, pdf_page); CREATE INDEX ix_topics_src ON topics(source_id, seq); CREATE INDEX ix_examples_topic ON examples(topic_id); CREATE INDEX ix_refs_page ON source_refs(from_page_id); CREATE INDEX ix_rule_concepts ON rule_concepts(concept_id); CREATE INDEX ix_rule_examples ON rule_examples(example_id);
CREATE INDEX ix_items ON exercise_items(part_id); CREATE INDEX ix_xlinks ON xlinks(src_kind, src_id); CREATE INDEX ix_index_terms ON index_entries(source_id, term);
CREATE VIRTUAL TABLE search_fts USING fts5(kind, title, text, ref_id UNINDEXED, tokenize='unicode61 remove_diacritics 2');
