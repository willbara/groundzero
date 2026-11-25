-- The app's own copy of an article's headline image (`img` stays the address the feed gave). `image` is the stored
-- file's name; `image_tries` counts attempts, and reaches its limit at once for a picture that will never do.
ALTER TABLE articles ADD COLUMN image TEXT;
ALTER TABLE articles ADD COLUMN image_tries INTEGER NOT NULL DEFAULT 0;
ALTER TABLE articles ADD COLUMN image_note TEXT;
-- So that tidying stored pictures reads only the articles that have one.
CREATE INDEX articles_with_image ON articles(published_at, image) WHERE image IS NOT NULL;
