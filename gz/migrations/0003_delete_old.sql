-- Articles deleted for age, kept as short hashes of their address and feed ID, so that a feed still listing one
-- can't bring it back.
CREATE TABLE deleted_items (key TEXT PRIMARY KEY) WITHOUT ROWID;
-- Deleting an article makes SQLite look for the rows that point at it; without these it reads both tables each time.
CREATE INDEX stories_lead ON stories(lead_article_id);
CREATE INDEX facts_article ON facts(article_id);
