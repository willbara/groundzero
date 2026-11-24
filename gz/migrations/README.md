# Migrations

`gz/schema.sql` is schema version 1 (every table `CREATE … IF NOT EXISTS`, so it is safe to re-run).
Changes after that go here as `NNNN_short_name.sql`, numbered from 0002. On startup `gz.db.migrate()`
applies, in order and each in its own transaction, every file whose number is above
`meta.schema_version`, then records the new version. Never edit a file that has shipped; add a new one.
