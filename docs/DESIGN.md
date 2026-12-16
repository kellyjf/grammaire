# Grammar data model (schema v2)

Goal: one schema into which any grammar reference can be mapped, and from which rules, examples, quizzes, exercises and flashcards can be drawn with a path back to the page they came from.

## Six layers
| Layer | Tables | Holds |
|---|---|---|
| A. Source | sources, pages, topics, passages, source_refs, index_entries/locations, glossary_entries | What each book says and where. Pages are book pages (a spread = two rows, `pdf_half` L/R). Topics are the book's own outline. Passages are typed text units (definition, case, remark, warning, test, observation, list, table…). |
| B. Concept | concepts, concept_labels, concept_relations, topic_concepts | A book-independent vocabulary of grammar notions. Each book's own term is kept as a label; each book's topic is aligned to concepts (same / broader / narrower / overlaps; proposed → confirmed). |
| C. Rule | rules, rule_concepts, rule_passages, rule_steps, rule_relations, levels | One testable statement each, typed (usage, form, agreement, exception, diagnostic…), with norm status, register, region and level. Many-to-many support from passages (`states`, `exemplifies`, `qualifies`, `disagrees`). Exceptions are rules linked by `exception_of`. |
| D. Material | citations, examples, example_spans, rule_examples, lexical_sets(+members), paradigms(+forms, members) | Examples with annotated spans (tested word, error, correction, grammatical role) so cloze items can be generated; closed word lists; conjugation and inflection tables. |
| E. Exercise | exercises, exercise_materials, exercise_parts, exercise_items, item_answers, item_choices, item_rules, exercise_concepts | Workbook structure: exercise → parts (a, b) → items, shared texts/tables, several accepted answers, link from each item to the rule(s) it tests. |
| F. Study | flashcards, decks, quizzes, learners, attempts, card_reviews | Cards and quizzes built from rules, examples, items, paradigm forms and glossary entries. The learner tables stay empty until an app uses them. |
Cross-cutting: `xlinks` (to difficulties entries, nuance clusters), `translations`, `review_log`, `schema_meta`.

## What each of the four books maps to
| Book | Contributes | Notes |
|---|---|---|
| Petit bon usage | topics (446-entry outline), passages, cited examples, norm/variation remarks, conjugation tables, index of notions | Clean text layer; cleanest source for `rules` and `examples`. |
| Grevisse de l'enseignant | compact explanations, **diagnostic tests** (`rule_type='diagnostic'` + `rule_steps`), margin cross-references (`source_refs`), annotated examples (`example_spans`), glossary, homophones, 70 model verbs (`paradigms`) | Printed page = PDF page − 2. |
| Grevisse de l'étudiant | linguistic descriptions, text/discourse chapters, bibliographies | Different terminology (concept labels). Spreads. |
| 500 exercices B2 | exercises, parts, items, "Observez" guided-discovery questions (`item_type='observe'`), corrigés (`item_answers`) | Exercise numbers restart in each unit, so the key is (source, unit, number). Spreads. |

## Decisions, and the evidence for each
- **Terminology varies between books** (what one calls *proposition conjonctive*, another calls *subordonnée complétive*): concepts are separate from labels, and every book's topic is aligned to a concept instead of being merged.
- **The same rule appears in several books, sometimes worded differently or only partly** (the "à, de, en se répètent" rule and its exceptions): rules link to passages many-to-many, and a query can list books that cover a concept but have no passage for a rule.
- **Books record variation** (usage populaire, critiqué par l'Académie): `norm_status`, `register`, `region` on rules and examples.
- **Rules are not always statements; some are procedures** (the teacher's book's "Test 1 / Test 2"): `diagnostic` rules with ordered `rule_steps`.
- **Cloze items need the tested word marked**: `example_spans` with `role='target'` replaces a bare cloze column.
- **Spreads and mismatched page numbers**: `pages` has `pdf_half` and `printed_page` (text).
- **Books point at each other** ("➤ L'adverbe 3.6 p. 188"): `source_refs`, resolved to a topic once the outline is loaded.
- **Origin is always recorded** (`extracted`, `curated`, `generated`), with a review status, so copied material is never confused with written material.

## Validation
`validate_model.py` loads real content from all four books into the schema (the preposition-repetition rule from two books, the teacher's test box and margin reference, the three terms for *subordonnée complétive*, and workbook exercise 61 from a scanned spread) and runs ten queries across them. All ten pass; integrity and foreign-key checks are clean. 24 of 47 tables were exercised.

## Not yet tested or decided
- Paradigms, lexical sets, index/glossary, levels, translations and the learner tables have not been loaded with real data.
- Exercise answers are not linked yet: corrigés are organised by unit, and the unit boundaries in the workbook still have to be parsed.
- Concept alignments in the demo are hand-made; at scale they would be proposed from titles and index terms and then confirmed.
- The v1 pilot loaders (`pbu_load.py`, `pbu_curate.py`) target the first schema and need porting.
