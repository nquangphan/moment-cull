CREATE TABLE similarity_settings(
  session_id TEXT PRIMARY KEY REFERENCES sessions ON DELETE CASCADE,
  threshold INTEGER NOT NULL CHECK(threshold BETWEEN 70 AND 100),
  scope TEXT NOT NULL CHECK(scope IN ('session','moment','library','selected')),
  moment_id TEXT, selected_json TEXT
);
CREATE TABLE similarity_index_state(
  scope_key TEXT PRIMARY KEY, signature TEXT NOT NULL
);
CREATE TABLE similarity_features(
  photo_id TEXT PRIMARY KEY REFERENCES photos ON DELETE CASCADE,
  content_hash TEXT NOT NULL, version TEXT NOT NULL, model_revision TEXT NOT NULL,
  embedding BLOB, phash TEXT, dhash TEXT, structure BLOB, aspect REAL,
  error TEXT
);
CREATE TABLE similarity_pairs(
  left_id TEXT NOT NULL REFERENCES similarity_features(photo_id) ON DELETE CASCADE,
  right_id TEXT NOT NULL REFERENCES similarity_features(photo_id) ON DELETE CASCADE,
  version TEXT NOT NULL, score REAL NOT NULL, signals TEXT NOT NULL,
  PRIMARY KEY(left_id,right_id), CHECK(left_id < right_id)
);
CREATE INDEX similarity_pairs_right ON similarity_pairs(right_id);
CREATE INDEX similarity_pairs_score ON similarity_pairs(version,score);
CREATE TABLE similarity_overrides(
  scope_key TEXT NOT NULL, photo_id TEXT NOT NULL REFERENCES photos ON DELETE CASCADE,
  content_hash TEXT NOT NULL, group_id TEXT,
  PRIMARY KEY(scope_key,photo_id)
);
CREATE TABLE similarity_groups(
  scope_key TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, metadata TEXT NOT NULL,
  PRIMARY KEY(scope_key,kind,id)
);
CREATE TABLE similarity_members(
  scope_key TEXT NOT NULL, kind TEXT NOT NULL, group_id TEXT NOT NULL,
  photo_id TEXT NOT NULL REFERENCES photos ON DELETE CASCADE,
  PRIMARY KEY(scope_key,kind,photo_id),
  FOREIGN KEY(scope_key,kind,group_id) REFERENCES similarity_groups(scope_key,kind,id) ON DELETE CASCADE
);
CREATE TRIGGER similarity_content_changed AFTER UPDATE OF content_hash,decode_status ON photos
WHEN OLD.content_hash IS NOT NEW.content_hash OR NEW.decode_status != 'ready'
BEGIN
  DELETE FROM similarity_features WHERE photo_id=NEW.id;
  DELETE FROM similarity_overrides WHERE photo_id=NEW.id;
  DELETE FROM similarity_groups WHERE (scope_key,kind,id) IN
    (SELECT scope_key,kind,group_id FROM similarity_members WHERE photo_id=NEW.id);
END;
CREATE TRIGGER similarity_photo_unavailable AFTER UPDATE OF availability ON photos
WHEN OLD.availability IS NOT NEW.availability
BEGIN
  DELETE FROM similarity_groups WHERE (scope_key,kind,id) IN
    (SELECT scope_key,kind,group_id FROM similarity_members WHERE photo_id=NEW.id);
END;
CREATE TRIGGER similarity_photo_removed BEFORE DELETE ON photos
BEGIN
  DELETE FROM similarity_groups WHERE (scope_key,kind,id) IN
    (SELECT scope_key,kind,group_id FROM similarity_members WHERE photo_id=OLD.id);
END;
ALTER TABLE jobs ADD COLUMN options_json TEXT;
PRAGMA user_version=3;
