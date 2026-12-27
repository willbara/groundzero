-- The rule in force at assignment time. Earlier joins have no record of it.
ALTER TABLE story_articles ADD COLUMN join_rule TEXT;
