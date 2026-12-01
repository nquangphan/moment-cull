ALTER TABLE photos ADD COLUMN is_export_selected INTEGER NOT NULL DEFAULT 0 CHECK(is_export_selected IN (0,1));
CREATE INDEX photos_export_selection ON photos(session_id) WHERE is_export_selected=1;
ALTER TABLE ai_results ADD COLUMN bad_signals TEXT;
ALTER TABLE ai_results ADD COLUMN fingerprint TEXT;
ALTER TABLE ai_results ADD COLUMN smart_error TEXT;
ALTER TABLE similarity_groups ADD COLUMN moment_id TEXT;
DELETE FROM similarity_groups;
DELETE FROM similarity_index_state;
UPDATE similarity_settings SET scope='session', moment_id=NULL WHERE scope='library';
INSERT OR IGNORE INTO similarity_overrides(scope_key,photo_id,content_hash,group_id)
SELECT 'session:'||p.session_id,o.photo_id,o.content_hash,o.group_id
FROM similarity_overrides o JOIN photos p ON p.id=o.photo_id
WHERE o.scope_key LIKE 'moment:'||p.session_id||':%' OR o.scope_key LIKE 'selected:'||p.session_id||':%'
ORDER BY o.scope_key,o.photo_id;
DELETE FROM similarity_pairs
WHERE NOT EXISTS (SELECT 1 FROM moment_members a JOIN moment_members b ON a.moment_id=b.moment_id
                  WHERE a.photo_id=left_id AND b.photo_id=right_id);
CREATE TRIGGER similarity_pair_moment BEFORE INSERT ON similarity_pairs
WHEN NOT EXISTS (SELECT 1 FROM moment_members a JOIN moment_members b ON a.moment_id=b.moment_id
                 WHERE a.photo_id=NEW.left_id AND b.photo_id=NEW.right_id)
BEGIN
  SELECT RAISE(ABORT,'Similarity pairs must belong to one Moment');
END;
CREATE TRIGGER similarity_group_moment BEFORE INSERT ON similarity_members
WHEN NOT EXISTS (SELECT 1 FROM similarity_groups g JOIN moment_members m ON m.moment_id=g.moment_id
                 WHERE g.scope_key=NEW.scope_key AND g.kind=NEW.kind AND g.id=NEW.group_id AND m.photo_id=NEW.photo_id)
BEGIN
  SELECT RAISE(ABORT,'Similarity group members must belong to one Moment');
END;
CREATE TABLE photo_analysis_running(
  photo_id TEXT PRIMARY KEY REFERENCES photos ON DELETE CASCADE,
  job_id TEXT NOT NULL REFERENCES jobs ON DELETE CASCADE
);
CREATE TABLE export_destinations(destination TEXT PRIMARY KEY);
CREATE TABLE export_jobs(
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions ON DELETE CASCADE,
  destination TEXT NOT NULL, created_at TEXT NOT NULL,
  status TEXT NOT NULL, cancel_requested INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX export_jobs_session ON export_jobs(session_id,created_at);
CREATE TABLE export_job_items(
  job_id TEXT NOT NULL REFERENCES export_jobs ON DELETE CASCADE,
  photo_id TEXT REFERENCES photos ON DELETE SET NULL, source TEXT NOT NULL,
  identity TEXT NOT NULL, bytes INTEGER NOT NULL, destination TEXT,
  status TEXT NOT NULL, error TEXT, PRIMARY KEY(job_id,source)
);
PRAGMA user_version=4;
