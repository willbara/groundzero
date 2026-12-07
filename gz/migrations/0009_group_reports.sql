-- A reader's "This group is wrong" on one matched group. `group_key` is groupcheck.key of the lines as shown, so a
-- report follows the same group however often the story is rebuilt. Kept: a story merged away or pruned
-- keeps its reports.
CREATE TABLE group_reports (
  id         INTEGER PRIMARY KEY,
  group_key  TEXT NOT NULL,
  story_id   TEXT NOT NULL,                  -- no foreign key: a merge or a prune must not lose a report
  reason     TEXT NOT NULL,
  at         TEXT NOT NULL
);
CREATE INDEX group_reports_key ON group_reports(group_key);
CREATE INDEX group_reports_story ON group_reports(story_id);
