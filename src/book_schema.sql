-- Per-book database (data/books/<code>.db): one book, its pages, its text with positions, and its own outline as a tree.
-- The tables follow the source layer of the unified schema (../schema.sql, layer A) so that the merge is a copy,
-- with extra columns for positions: every row can be opened in the PDF at (pdf_page, y), y in PDF points from the top
-- of the page as displayed. For double-page spreads a book page is one half of a PDF page (half 'L' or 'R').
PRAGMA foreign_keys = ON;

CREATE TABLE book (
  code TEXT PRIMARY KEY, title TEXT NOT NULL, short_title TEXT, author TEXT, publisher TEXT, year INTEGER,
  source_kind TEXT NOT NULL, audience TEXT, layout TEXT NOT NULL,          -- 'single' | 'spread'
  pdf_filename TEXT NOT NULL,                                              -- file in sources/
  output_pdf TEXT,                                                         -- searchable, linked copy in output/
  pdf_pages INTEGER NOT NULL, text_origin TEXT NOT NULL, outline_origin TEXT NOT NULL,
  printed_page_rule TEXT, built_at TEXT NOT NULL, notes TEXT);

CREATE TABLE pages (                    -- one row per BOOK page
  id INTEGER PRIMARY KEY, seq INTEGER NOT NULL,                          -- reading order
  pdf_page INTEGER NOT NULL, pdf_half TEXT NOT NULL DEFAULT '' CHECK (pdf_half IN ('','L','R')),
  printed_page TEXT,                                                       -- as printed (from the page itself or the book-wide offset)
  printed_page_detected TEXT,                                              -- the number read on the page, when one was found
  x0 REAL, y0 REAL, x1 REAL, y1 REAL,                                      -- the book page inside the PDF page (points)
  pdf_width REAL, pdf_height REAL,
  text_source TEXT NOT NULL CHECK (text_source IN ('native','ocr')),      -- the PDF's own text layer, or Tesseract
  text_quality REAL,                                                       -- share of word-like tokens, 0..1
  running_header TEXT, is_body INTEGER NOT NULL DEFAULT 1,
  text_raw TEXT NOT NULL, UNIQUE (pdf_page, pdf_half));

CREATE TABLE topics (                   -- the book's own table of contents, as a tree
  id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES topics(id), seq INTEGER NOT NULL, depth INTEGER NOT NULL,
  topic_type TEXT NOT NULL DEFAULT 'section' CHECK (topic_type IN ('front_matter','part','chapter','section','subsection','subsubsection','appendix','glossary','index','exercise_unit','other')),
  number_label TEXT,                                                       -- '3.2', 'Chapitre 7', 'A.' as printed
  title TEXT NOT NULL, path TEXT NOT NULL,                                 -- 'Partie 3 > Le nom > Le genre du nom'
  printed_page TEXT,                                                       -- as given by the book's table of contents
  start_page_id INTEGER REFERENCES pages(id), end_page_id INTEGER REFERENCES pages(id),
  pdf_page INTEGER, pdf_half TEXT, y REAL,                                 -- where the section starts (heading position when found)
  end_pdf_page INTEGER, end_y REAL,                                        -- where the next section at the same or a higher level starts
  located TEXT NOT NULL DEFAULT 'page' CHECK (located IN ('heading','link','page')),   -- how precisely the start is known
  origin TEXT NOT NULL);                                                   -- 'bookmarks' | 'linked_toc' | 'outline_file'

CREATE TABLE lines (                    -- every text line, with its box, in reading order, attached to the section it falls in
  id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES pages(id), seq INTEGER NOT NULL,
  topic_id INTEGER REFERENCES topics(id), block INTEGER,
  x0 REAL, y0 REAL, x1 REAL, y1 REAL, size REAL, flags INTEGER NOT NULL DEFAULT 0,   -- flags: 1 bold, 2 italic (text layer only)
  text TEXT NOT NULL, styled TEXT);                                        -- styled: JSON [[text, flags, size], ...] when known

CREATE TABLE passages (                 -- paragraphs: consecutive lines of one block, typed by simple cues
  id INTEGER PRIMARY KEY, topic_id INTEGER REFERENCES topics(id), page_id INTEGER NOT NULL REFERENCES pages(id), seq INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('heading','definition','explanation','case','remark','warning','test','observation','list','table','note','example_block','bibliography','other')),
  label TEXT, text TEXT NOT NULL, y0 REAL, y1 REAL, first_line_id INTEGER, last_line_id INTEGER);

CREATE TABLE examples (                 -- example sentences recognised by their typography (italic in the text layer)
  id INTEGER PRIMARY KEY, passage_id INTEGER REFERENCES passages(id), topic_id INTEGER REFERENCES topics(id), page_id INTEGER REFERENCES pages(id),
  text TEXT NOT NULL, citation TEXT, y REAL);

CREATE TABLE source_refs (              -- the book's own pointers: '(3.6 p. 188)', '› Accent final de groupe', '§ 236', TOC lines
  id INTEGER PRIMARY KEY, from_page_id INTEGER NOT NULL REFERENCES pages(id), from_topic_id INTEGER REFERENCES topics(id),
  raw_text TEXT NOT NULL, ref_kind TEXT NOT NULL DEFAULT 'see' CHECK (ref_kind IN ('see','toc','index','glossary','pdf_link')),
  x0 REAL, y0 REAL, x1 REAL, y1 REAL,                                      -- where the reference is printed (for links)
  to_topic_id INTEGER REFERENCES topics(id), to_page_id INTEGER REFERENCES pages(id), to_y REAL,
  resolved INTEGER NOT NULL DEFAULT 0);

CREATE TABLE index_entries (            -- the book's index of notions
  id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES index_entries(id), term TEXT NOT NULL, raw TEXT, page_id INTEGER REFERENCES pages(id));
CREATE TABLE index_locations (entry_id INTEGER NOT NULL REFERENCES index_entries(id), printed_page TEXT NOT NULL, page_id INTEGER REFERENCES pages(id), topic_id INTEGER REFERENCES topics(id));

CREATE INDEX ix_pages_pdf ON pages(pdf_page, pdf_half);
CREATE INDEX ix_topics_parent ON topics(parent_id, seq);
CREATE INDEX ix_lines_page ON lines(page_id, seq);
CREATE INDEX ix_lines_topic ON lines(topic_id);
CREATE INDEX ix_passages_topic ON passages(topic_id, seq);
CREATE VIRTUAL TABLE text_fts USING fts5(kind, ref_id UNINDEXED, title, text, tokenize='unicode61 remove_diacritics 2');
