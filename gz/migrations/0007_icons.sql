-- The app's copy of a source's icon, for sources that don't come with one: `icon` is the stored file's name,
-- `icon_checked` when it was last looked for, `icon_note` where it came from or why there is none.
ALTER TABLE feeds ADD COLUMN icon TEXT;
ALTER TABLE feeds ADD COLUMN icon_checked TEXT;
ALTER TABLE feeds ADD COLUMN icon_note TEXT;
