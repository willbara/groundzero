-- What each model call measured, tied to the model file and how it ran, so Settings → Model can show the performance of
-- every file from this machine's own runs. Calls recorded before this have none of it (the model's name stands in).
ALTER TABLE llm_calls ADD COLUMN file TEXT;        -- the model file served, e.g. Qwen3.5-4B-Q4_K_M.gguf
ALTER TABLE llm_calls ADD COLUMN profile TEXT;     -- cpu | gpu
ALTER TABLE llm_calls ADD COLUMN reasoning INTEGER; -- 1 when the chat model was let think
ALTER TABLE llm_calls ADD COLUMN items INTEGER;    -- articles in the call: 1 to extract, a batch to embed
ALTER TABLE llm_calls ADD COLUMN proposed INTEGER; -- extract: facts the model gave for the article
ALTER TABLE llm_calls ADD COLUMN verified INTEGER; -- extract: of those, the ones whose quote was found in the article
CREATE INDEX llm_calls_file ON llm_calls(kind, file);
