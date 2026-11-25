-- So that everyday steps don't read the whole archive: numbering and finding stories, looking up a source's
-- latest article and an item's ID, and listing the pages still waiting for their full text.
CREATE INDEX stories_seq ON stories(seq);
CREATE INDEX stories_last ON stories(last_at);
CREATE INDEX articles_feed_published ON articles(feed_id, published_at);
CREATE INDEX articles_feed_guid ON articles(feed_id, guid);
CREATE INDEX articles_untried ON articles(feed_id) WHERE fulltext_at IS NULL;
-- Grouping looks through every article for any still without a story; this lets it do that without reading them.
CREATE INDEX articles_published_feed ON articles(published_at, id, feed_id);
-- Deleting old run history makes SQLite look for the rows that point at a run; without these it reads each table.
CREATE INDEX facts_run ON facts(run_id);
CREATE INDEX llm_calls_run ON llm_calls(run_id);
CREATE INDEX story_facts_run ON story_facts(run_id);
