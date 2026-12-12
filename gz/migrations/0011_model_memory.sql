-- The model server's memory when a run finished, and the context it ran with, beside what each call measured
-- (Settings → Model shows them per model file; gz/perf.py reads them).
ALTER TABLE llm_calls ADD COLUMN peak_mb INTEGER;  -- the server process's peak resident memory since it started (VmHWM)
ALTER TABLE llm_calls ADD COLUMN anon_mb INTEGER;  -- of its resident memory, what is not the model file's pages (RssAnon)
ALTER TABLE llm_calls ADD COLUMN ctx INTEGER;      -- total context the server ran with
