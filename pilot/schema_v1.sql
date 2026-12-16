-- Grammar knowledge base: traceable source text -> atomic rules -> examples -> exercises / flashcards / quizzes.
-- sources and pages are identical to the difficulties database so the two can live in one SQLite file.
PRAGMA foreign_keys = ON;

CREATE TABLE sources (
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, title TEXT NOT NULL, author TEXT, publisher TEXT, year INTEGER,
  language TEXT NOT NULL DEFAULT 'fr', pdf_filename TEXT NOT NULL, pdf_pages INTEGER NOT NULL,
  text_origin TEXT NOT NULL, notes TEXT);
CREATE TABLE pages (
  id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), pdf_page INTEGER NOT NULL, printed_page INTEGER,
  running_header TEXT, is_body INTEGER NOT NULL DEFAULT 1, text_raw TEXT NOT NULL, UNIQUE (source_id, pdf_page));

-- ============ 1. The books' own structure (traceable layer) ============
CREATE TABLE topics (                 -- the table of contents of each book, as a tree
  id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id), parent_id INTEGER REFERENCES topics(id),
  seq INTEGER NOT NULL, depth INTEGER NOT NULL, number_label TEXT, title TEXT NOT NULL,
  start_page_id INTEGER REFERENCES pages(id), end_page_id INTEGER REFERENCES pages(id));
CREATE TABLE passages (               -- units of source text under a topic, in reading order
  id INTEGER PRIMARY KEY, topic_id INTEGER NOT NULL REFERENCES topics(id), page_id INTEGER NOT NULL REFERENCES pages(id),
  seq INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('definition','explanation','case','remark','list','table','note')),
  label TEXT,                         -- '1°', '2°', 'Remarque' ...
  text TEXT NOT NULL);

-- ============ 2. Cross-book vocabulary of grammar ============
CREATE TABLE concepts (               -- canonical grammar notions, independent of any book (préposition, subjonctif, accord du participe ...)
  id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES concepts(id), slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, description TEXT);
CREATE TABLE topic_concepts (         -- aligns each book's topics with the shared concepts
  topic_id INTEGER NOT NULL REFERENCES topics(id), concept_id INTEGER NOT NULL REFERENCES concepts(id),
  PRIMARY KEY (topic_id, concept_id));

-- ============ 3. Atomic rules (the quiz-able layer) ============
CREATE TABLE rules (
  id INTEGER PRIMARY KEY, concept_id INTEGER NOT NULL REFERENCES concepts(id),
  statement TEXT NOT NULL,            -- ONE testable assertion, short
  explanation TEXT,                   -- fuller wording / conditions
  rule_type TEXT NOT NULL CHECK (rule_type IN ('definition','form','agreement','usage','position','exception','spelling','pronunciation','register')),
  level TEXT,                         -- CEFR (A1..C2) when known, e.g. taken from the exercise book
  register TEXT,                      -- 'standard','formal','familiar','literary' ...
  origin TEXT NOT NULL CHECK (origin IN ('extracted','curated','generated')),   -- who wrote the wording
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed','rejected')));
CREATE TABLE rule_passages (          -- provenance: which source passages support the rule
  rule_id INTEGER NOT NULL REFERENCES rules(id), passage_id INTEGER NOT NULL REFERENCES passages(id), PRIMARY KEY (rule_id, passage_id));
CREATE TABLE rule_exceptions (
  id INTEGER PRIMARY KEY, rule_id INTEGER NOT NULL REFERENCES rules(id), text TEXT NOT NULL, passage_id INTEGER REFERENCES passages(id));
CREATE TABLE rule_relations (
  from_rule_id INTEGER NOT NULL REFERENCES rules(id), to_rule_id INTEGER NOT NULL REFERENCES rules(id),
  relation TEXT NOT NULL CHECK (relation IN ('prerequisite','exception_of','contrasts_with','see_also','generalizes')),
  PRIMARY KEY (from_rule_id, to_rule_id, relation));

-- ============ 4. Language material ============
CREATE TABLE citations (id INTEGER PRIMARY KEY, author TEXT, work TEXT, year INTEGER, raw TEXT NOT NULL);
CREATE TABLE examples (
  id INTEGER PRIMARY KEY, passage_id INTEGER REFERENCES passages(id), rule_id INTEGER REFERENCES rules(id),
  text TEXT NOT NULL, is_correct INTEGER NOT NULL DEFAULT 1,
  corrected_example_id INTEGER REFERENCES examples(id),   -- faulty sentence -> its corrected twin (minimal pairs)
  cloze_text TEXT, cloze_answer TEXT,                     -- 'à mon père ___ à Ted' / 'et'   (ready for fill-in exercises and cloze cards)
  note TEXT,                                              -- the book's gloss, e.g. 'Rapport de lieu.'
  citation_id INTEGER REFERENCES citations(id), origin TEXT NOT NULL DEFAULT 'extracted' CHECK (origin IN ('extracted','curated','generated')));
CREATE TABLE lexical_sets (           -- closed lists worth memorising: principal prepositions, verbs taking the subjunctive ...
  id INTEGER PRIMARY KEY, concept_id INTEGER REFERENCES concepts(id), rule_id INTEGER REFERENCES rules(id), passage_id INTEGER REFERENCES passages(id), label TEXT NOT NULL);
CREATE TABLE lexical_set_members (set_id INTEGER NOT NULL REFERENCES lexical_sets(id), form TEXT NOT NULL, note TEXT, PRIMARY KEY (set_id, form));
CREATE TABLE paradigms (              -- conjugation / agreement tables
  id INTEGER PRIMARY KEY, concept_id INTEGER REFERENCES concepts(id), passage_id INTEGER REFERENCES passages(id), label TEXT NOT NULL, lemma TEXT, tense TEXT, mood TEXT);
CREATE TABLE paradigm_cells (id INTEGER PRIMARY KEY, paradigm_id INTEGER NOT NULL REFERENCES paradigms(id), person TEXT, number TEXT, gender TEXT, form TEXT NOT NULL);
CREATE TABLE xlinks (                 -- generic link to rows of other databases/modules (e.g. a difficulties entry or a nuance cluster)
  id INTEGER PRIMARY KEY, src_kind TEXT NOT NULL, src_id INTEGER NOT NULL, dst_kind TEXT NOT NULL, dst_id INTEGER NOT NULL, relation TEXT NOT NULL DEFAULT 'see_also');

-- ============ 5. Exercises, flashcards, quizzes ============
CREATE TABLE exercises (
  id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES sources(id), page_id INTEGER REFERENCES pages(id),
  number_label TEXT,                  -- as printed ('16', 'Bilan 3')
  topic_id INTEGER REFERENCES topics(id), concept_id INTEGER REFERENCES concepts(id), level TEXT,
  exercise_type TEXT NOT NULL CHECK (exercise_type IN ('multiple_choice','fill_blank','transform','error_spotting','matching','classify','rewrite','free_production')),
  instruction TEXT NOT NULL, stem TEXT,           -- stem = shared text/model ('Exemple : ...')
  origin TEXT NOT NULL CHECK (origin IN ('book','generated')), answer_page_id INTEGER REFERENCES pages(id));
CREATE TABLE exercise_items (
  id INTEGER PRIMARY KEY, exercise_id INTEGER NOT NULL REFERENCES exercises(id), seq INTEGER NOT NULL, label TEXT,
  prompt TEXT NOT NULL, answer TEXT,              -- canonical answer (from the book's corrigé when origin = book)
  alt_answers TEXT,                               -- JSON array
  explanation TEXT, example_id INTEGER REFERENCES examples(id));
CREATE TABLE exercise_choices (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES exercise_items(id), seq INTEGER NOT NULL, text TEXT NOT NULL, is_correct INTEGER NOT NULL DEFAULT 0);
CREATE TABLE item_rules (             -- which rule(s) an item tests: this is what lets a wrong answer point back to the rule
  item_id INTEGER NOT NULL REFERENCES exercise_items(id), rule_id INTEGER NOT NULL REFERENCES rules(id), PRIMARY KEY (item_id, rule_id));
CREATE TABLE flashcards (
  id INTEGER PRIMARY KEY, card_type TEXT NOT NULL CHECK (card_type IN ('rule','cloze','paradigm','lexical','contrast')),
  front TEXT NOT NULL, back TEXT NOT NULL,
  rule_id INTEGER REFERENCES rules(id), example_id INTEGER REFERENCES examples(id), item_id INTEGER REFERENCES exercise_items(id), paradigm_cell_id INTEGER REFERENCES paradigm_cells(id),
  origin TEXT NOT NULL CHECK (origin IN ('derived','curated','generated')), status TEXT NOT NULL DEFAULT 'draft');
CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, concept_id INTEGER REFERENCES concepts(id), level TEXT);
CREATE TABLE deck_cards (deck_id INTEGER NOT NULL REFERENCES decks(id), card_id INTEGER NOT NULL REFERENCES flashcards(id), PRIMARY KEY (deck_id, card_id));
CREATE TABLE quizzes (id INTEGER PRIMARY KEY, title TEXT NOT NULL, concept_id INTEGER REFERENCES concepts(id), level TEXT);
CREATE TABLE quiz_items (quiz_id INTEGER NOT NULL REFERENCES quizzes(id), item_id INTEGER NOT NULL REFERENCES exercise_items(id), seq INTEGER NOT NULL, PRIMARY KEY (quiz_id, item_id));

CREATE INDEX ix_topics_src ON topics(source_id, parent_id); CREATE INDEX ix_passages_topic ON passages(topic_id, seq);
CREATE INDEX ix_rules_concept ON rules(concept_id); CREATE INDEX ix_examples_rule ON examples(rule_id);
CREATE INDEX ix_items_ex ON exercise_items(exercise_id); CREATE INDEX ix_xlinks ON xlinks(src_kind, src_id);
CREATE VIRTUAL TABLE search_fts USING fts5(kind, title, text, ref_id UNINDEXED, tokenize='unicode61 remove_diacritics 2');
