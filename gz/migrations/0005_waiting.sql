-- Which articles are in no story yet. Looking for them otherwise reads every article ever stored. The triggers
-- keep the mark, so nothing that writes stories has to. Only the waiting rows are written here (the default is
-- the common case), so adding it to a large database stays quick.
ALTER TABLE articles ADD COLUMN waiting INTEGER NOT NULL DEFAULT 0;
UPDATE articles SET waiting=1 WHERE NOT EXISTS (SELECT 1 FROM story_articles sa WHERE sa.article_id=articles.id);
CREATE INDEX articles_waiting ON articles(published_at) WHERE waiting=1;
CREATE TRIGGER articles_new_waits AFTER INSERT ON articles BEGIN
  UPDATE articles SET waiting=1 WHERE id=NEW.id;
END;
CREATE TRIGGER story_articles_joined AFTER INSERT ON story_articles BEGIN
  UPDATE articles SET waiting=0 WHERE id=NEW.article_id;
END;
CREATE TRIGGER story_articles_left AFTER DELETE ON story_articles BEGIN
  UPDATE articles SET waiting=1 WHERE id=OLD.article_id;
END;
