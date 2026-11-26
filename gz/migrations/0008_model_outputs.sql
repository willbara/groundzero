-- What the chat model returned for one exact request, so that reading unchanged text again gives the same facts and
-- takes no model time. `key` is a hash of everything sent (model, prompt, text, schema, sampling settings).
CREATE TABLE model_outputs (
  key        TEXT PRIMARY KEY,
  article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  data       TEXT NOT NULL,                  -- the model's JSON, before cleaning
  cut_off    INTEGER NOT NULL DEFAULT 0,     -- it hit the output limit
  at         TEXT NOT NULL
);
CREATE INDEX model_outputs_article ON model_outputs(article_id);
