ALTER TABLE photos ADD COLUMN content_hash TEXT;
ALTER TABLE ai_results ADD COLUMN context_delta REAL NOT NULL DEFAULT 0;
ALTER TABLE trash_journal ADD COLUMN restore_path TEXT;
PRAGMA user_version=2;
