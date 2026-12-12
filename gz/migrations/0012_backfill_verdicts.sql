-- Calls made before verification was counted per call: take the verdicts from the facts those calls produced, where
-- the story still holds them. A call whose facts are gone keeps no count (it isn't scored).
CREATE TEMP TABLE verdicts AS
  SELECT article_id, run_id, COUNT(*) AS n, SUM(status = 'verified') AS v
  FROM facts WHERE article_id IS NOT NULL AND run_id IS NOT NULL GROUP BY article_id, run_id;
CREATE INDEX verdicts_key ON verdicts(article_id, run_id);
UPDATE llm_calls
   SET proposed = (SELECT n FROM verdicts d WHERE d.article_id = llm_calls.article_id AND d.run_id = llm_calls.run_id),
       verified = (SELECT v FROM verdicts d WHERE d.article_id = llm_calls.article_id AND d.run_id = llm_calls.run_id)
 WHERE kind = 'extract' AND proposed IS NULL AND ok = 1 AND run_id IS NOT NULL
   AND EXISTS (SELECT 1 FROM verdicts d WHERE d.article_id = llm_calls.article_id AND d.run_id = llm_calls.run_id);
DROP TABLE verdicts;
