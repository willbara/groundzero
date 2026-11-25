-- The join score changed from a plain cosine to cosine plus word overlap, and grouping now spans folders by
-- default. A threshold or folder choice saved for the old score would group badly, so go back to the defaults.
DELETE FROM settings WHERE key IN ('sim', 'perFolder');
