-- Groundzero SQLite schema. All timestamps are UTC ISO-8601 text ("2026-11-23T23:15:00Z").
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS folders (
  id    TEXT PRIMARY KEY,
  name  TEXT NOT NULL,
  tone  TEXT NOT NULL DEFAULT 'sky',
  sort  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS feeds (
  id            TEXT PRIMARY KEY,
  folder_id     TEXT NOT NULL REFERENCES folders(id) ON UPDATE CASCADE,
  name          TEXT NOT NULL,
  domain        TEXT NOT NULL DEFAULT '',
  url           TEXT NOT NULL DEFAULT '',
  type          TEXT NOT NULL DEFAULT 'Other',
  country       TEXT NOT NULL DEFAULT '—',
  video         INTEGER NOT NULL DEFAULT 0,
  paused        INTEGER NOT NULL DEFAULT 0,
  cfg           TEXT NOT NULL DEFAULT '{}',      -- JSON: per-feed fetch profile (demo cfgOf)
  etag          TEXT,
  last_modified TEXT,
  last_ok_at    TEXT,
  last_fetch_at TEXT,
  fail_count    INTEGER NOT NULL DEFAULT 0,
  next_try_at   TEXT,
  health        TEXT NOT NULL DEFAULT 'ok' CHECK (health IN ('ok','warn','err')),
  health_note   TEXT NOT NULL DEFAULT '',
  sort          INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS feeds_url ON feeds(url) WHERE url <> '';

CREATE TABLE IF NOT EXISTS feed_fetch_log (
  id        INTEGER PRIMARY KEY,
  feed_id   TEXT NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
  at        TEXT NOT NULL,
  status    INTEGER,                                  -- HTTP status (304 = not modified); NULL on network error
  ms        REAL,
  new_items INTEGER NOT NULL DEFAULT 0,
  error     TEXT
);
CREATE INDEX IF NOT EXISTS feed_fetch_log_feed ON feed_fetch_log(feed_id, id);

CREATE TABLE IF NOT EXISTS articles (
  id            INTEGER PRIMARY KEY,
  feed_id       TEXT NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
  guid          TEXT,
  url           TEXT NOT NULL UNIQUE,
  title         TEXT NOT NULL,
  summary       TEXT NOT NULL DEFAULT '',          -- the feed's own summary
  text          TEXT NOT NULL DEFAULT '',          -- best stored text: full text if extracted, else summary
  text_quality  TEXT NOT NULL DEFAULT 'T' CHECK (text_quality IN ('F','P','T')),
  img           TEXT,
  published_at  TEXT NOT NULL,
  first_seen_at TEXT NOT NULL,
  content_hash  TEXT NOT NULL DEFAULT '',
  fulltext_at   TEXT,                              -- when full-text extraction was attempted
  fulltext_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS articles_pub ON articles(published_at);
CREATE INDEX IF NOT EXISTS articles_feed ON articles(feed_id);

CREATE TABLE IF NOT EXISTS article_revisions (
  id         INTEGER PRIMARY KEY,
  article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  field      TEXT NOT NULL CHECK (field IN ('title','text')),
  old        TEXT NOT NULL,
  new        TEXT NOT NULL,
  seen_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS revisions_article ON article_revisions(article_id);

CREATE TABLE IF NOT EXISTS embeddings (
  article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  model      TEXT NOT NULL,
  dim        INTEGER NOT NULL,
  vec        BLOB NOT NULL,                         -- float32, L2-normalized
  PRIMARY KEY (article_id, model)
);

CREATE TABLE IF NOT EXISTS stories (
  id              TEXT PRIMARY KEY,                 -- stable across runs
  folder_id       TEXT NOT NULL REFERENCES folders(id) ON UPDATE CASCADE,
  topic           TEXT,
  created_at      TEXT NOT NULL,
  last_at         TEXT NOT NULL,
  tier            TEXT NOT NULL DEFAULT 'C' CHECK (tier IN ('A','B','C')),
  lead_article_id INTEGER REFERENCES articles(id) ON DELETE SET NULL,
  seq             INTEGER NOT NULL,                 -- creation order (ties in ranking break on it)
  extracted       INTEGER NOT NULL DEFAULT 0,       -- facts extracted on demand ("extract now")
  extract_sig     TEXT                               -- article-set signature at last extraction
);
CREATE INDEX IF NOT EXISTS stories_folder ON stories(folder_id, last_at);

CREATE TABLE IF NOT EXISTS story_articles (
  story_id   TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  article_id INTEGER NOT NULL UNIQUE REFERENCES articles(id) ON DELETE CASCADE,
  sim        REAL,
  joined_at  TEXT NOT NULL,
  PRIMARY KEY (story_id, article_id)
);

CREATE TABLE IF NOT EXISTS story_events (
  id       INTEGER PRIMARY KEY,
  story_id TEXT NOT NULL,
  kind     TEXT NOT NULL,                            -- merge | split | refused_merge
  detail   TEXT NOT NULL DEFAULT '{}',
  at       TEXT NOT NULL
);

-- One row per fact the model (or fixture) proposed, one quote each. The gate decides `status`.
CREATE TABLE IF NOT EXISTS facts (
  id          INTEGER PRIMARY KEY,
  story_id    TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  article_id  INTEGER REFERENCES articles(id) ON DELETE SET NULL,
  feed_id     TEXT NOT NULL,                         -- outlet the quote comes from
  kind        TEXT NOT NULL CHECK (kind IN ('shared','unique','claim','figure')),
  text        TEXT NOT NULL,                         -- the fact (or figure value)
  quote       TEXT NOT NULL,
  who         TEXT,                                  -- claims: speaker
  claim_kind  TEXT,                                  -- claims: direct | attributed
  label       TEXT,                                  -- figures: what is measured
  outlets     TEXT NOT NULL DEFAULT '[]',            -- JSON: every outlet reporting it (after diff)
  ord         INTEGER NOT NULL DEFAULT 0,
  pre_dropped INTEGER NOT NULL DEFAULT 0,            -- fixture: arrived already rejected
  status      TEXT CHECK (status IN ('verified','moved','dropped')),
  drop_reason TEXT,
  drop_detail TEXT NOT NULL DEFAULT '{}',            -- JSON: miss/have, closest/sim, sentence
  run_id      INTEGER REFERENCES runs(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS facts_story ON facts(story_id);

-- The checked, grouped result of extract → verify → diff for a story (what the UI shows).
CREATE TABLE IF NOT EXISTS story_facts (
  story_id       TEXT PRIMARY KEY REFERENCES stories(id) ON DELETE CASCADE,
  run_id         INTEGER REFERENCES runs(id) ON DELETE SET NULL,
  model          TEXT,
  prompt_version TEXT,
  facts          TEXT NOT NULL,                    -- JSON, display shape (shared/numbers/unique/claims/dropped)
  sig            TEXT,                             -- article-set signature it was extracted from
  on_demand      INTEGER NOT NULL DEFAULT 0,       -- "extract now": not counted toward the daily cap
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_groups (
  id       INTEGER PRIMARY KEY,
  story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  kind     TEXT NOT NULL CHECK (kind IN ('shared','unique','figure')),
  label    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS fact_group_members (
  group_id INTEGER NOT NULL REFERENCES fact_groups(id) ON DELETE CASCADE,
  fact_id  INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
  PRIMARY KEY (group_id, fact_id)
);

CREATE TABLE IF NOT EXISTS runs (
  id             INTEGER PRIMARY KEY,
  started_at     TEXT NOT NULL,
  finished_at    TEXT,
  status         TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running','ok','warn','err')),
  trigger        TEXT NOT NULL DEFAULT 'manual',
  model          TEXT,
  prompt_version TEXT,
  stats          TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS run_log (
  id             INTEGER PRIMARY KEY,
  run_id         INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  ts             TEXT NOT NULL,
  level          TEXT NOT NULL DEFAULT 'info',
  stage          TEXT NOT NULL DEFAULT '',
  html_safe_text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS run_log_run ON run_log(run_id);

CREATE TABLE IF NOT EXISTS llm_calls (
  id                INTEGER PRIMARY KEY,
  run_id            INTEGER REFERENCES runs(id) ON DELETE SET NULL,
  story_id          TEXT,
  article_id        INTEGER,
  kind              TEXT NOT NULL,                   -- extract | embed | health
  model             TEXT,
  prompt_tokens     INTEGER,
  completion_tokens INTEGER,
  prompt_ms         REAL,
  gen_ms            REAL,
  ok                INTEGER NOT NULL DEFAULT 1,
  error             TEXT,
  at                TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookmarks (article_id INTEGER PRIMARY KEY REFERENCES articles(id) ON DELETE CASCADE, saved_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS read_state (story_id TEXT PRIMARY KEY, read_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);  -- JSON values, non-secret

CREATE TABLE IF NOT EXISTS workers (
  id           TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  url          TEXT NOT NULL,
  kind         TEXT NOT NULL DEFAULT 'cpu',
  enabled      INTEGER NOT NULL DEFAULT 1,
  last_seen_at TEXT,
  info         TEXT NOT NULL DEFAULT '{}'
);
