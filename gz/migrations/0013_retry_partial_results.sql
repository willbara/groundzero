-- Old success signatures also covered failed article calls. Let the next run retry these stories.
UPDATE story_facts SET sig = NULL WHERE story_id IN (
    SELECT sf.story_id FROM story_facts sf JOIN llm_calls lc
      ON lc.story_id = sf.story_id AND lc.run_id = sf.run_id
     WHERE lc.kind = 'extract' AND lc.ok = 0
);
UPDATE stories SET extract_sig = NULL WHERE id IN (SELECT story_id FROM story_facts WHERE sig IS NULL);

-- Feed revisions previously kept the vector made from the article before the edit.
DELETE FROM embeddings WHERE article_id IN (SELECT DISTINCT article_id FROM article_revisions);

-- Re-read feeds once. Older versions could store validators for a non-feed response or discard a full feed body.
UPDATE feeds SET etag = NULL, last_modified = NULL;
