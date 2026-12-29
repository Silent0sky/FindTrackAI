-- =====================================================================
-- FindTrack AI - SQLite Schema
-- Missing Person Detection & Multi-Camera Monitoring System
-- All timestamps are UTC ISO-8601 strings.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- 1. users
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    email           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT    NOT NULL,
    full_name       TEXT    NOT NULL DEFAULT '',
    phone           TEXT    NOT NULL DEFAULT '',
    role            TEXT    NOT NULL DEFAULT 'family'
                    CHECK (role IN ('super_admin','investigator','family','public')),
    is_active       INTEGER NOT NULL DEFAULT 1,
    must_change_pw  INTEGER NOT NULL DEFAULT 0,
    failed_logins   INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_users_role   ON users(role);
CREATE INDEX IF NOT EXISTS idx_users_active ON users(is_active);

-- ---------------------------------------------------------------------
-- 2. missing_persons
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS missing_persons (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    case_code           TEXT    NOT NULL UNIQUE,            -- e.g. MP-2026-0001
    registered_by       INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    full_name           TEXT    NOT NULL,
    age                 INTEGER CHECK (age IS NULL OR (age >= 0 AND age <= 120)),
    gender              TEXT    CHECK (gender IN ('male','female','other','unknown') OR gender IS NULL),
    height_cm           REAL,
    last_seen_date      TEXT    NOT NULL,                   -- ISO date
    last_seen_location  TEXT    NOT NULL,
    clothing_description        TEXT NOT NULL DEFAULT '',
    identifying_description     TEXT NOT NULL DEFAULT '',
    additional_notes            TEXT NOT NULL DEFAULT '',
    family_contact_name         TEXT NOT NULL DEFAULT '',
    family_contact_phone        TEXT NOT NULL DEFAULT '',
    family_contact_email        TEXT NOT NULL DEFAULT '',
    consent_public_directory    INTEGER NOT NULL DEFAULT 0,
    consent_family_notifications INTEGER NOT NULL DEFAULT 0,
    status              TEXT    NOT NULL DEFAULT 'pending_approval'
                        CHECK (status IN ('pending_approval','approved','under_investigation',
                                          'possible_match','found','closed','archived')),
    is_public           INTEGER NOT NULL DEFAULT 0,
    assigned_officer    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_mp_status   ON missing_persons(status);
CREATE INDEX IF NOT EXISTS idx_mp_public   ON missing_persons(is_public);
CREATE INDEX IF NOT EXISTS idx_mp_officer  ON missing_persons(assigned_officer);

-- ---------------------------------------------------------------------
-- 3. missing_person_images
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS missing_person_images (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    missing_person_id INTEGER NOT NULL REFERENCES missing_persons(id) ON DELETE CASCADE,
    file_path       TEXT    NOT NULL,       -- relative path under uploads/
    is_primary      INTEGER NOT NULL DEFAULT 0,
    is_approved     INTEGER NOT NULL DEFAULT 0,
    uploaded_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_mpi_person ON missing_person_images(missing_person_id);

-- ---------------------------------------------------------------------
-- 4. cameras
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cameras (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    camera_type     TEXT    NOT NULL
                    CHECK (camera_type IN ('usb','browser','rtsp','ip','onvif')),
    location        TEXT    NOT NULL DEFAULT '',
    -- usb: device_index; browser: managed via device session token
    device_index    INTEGER,
    rtsp_url        TEXT    NOT NULL DEFAULT '',
    ip_address      TEXT    NOT NULL DEFAULT '',
    stream_path     TEXT    NOT NULL DEFAULT '',
    username        TEXT    NOT NULL DEFAULT '',   -- encrypted at rest by app layer
    password_enc    TEXT    NOT NULL DEFAULT '',   -- Fernet-encrypted, never returned by APIs
    port            INTEGER,
    is_enabled      INTEGER NOT NULL DEFAULT 1,
    ai_enabled      INTEGER NOT NULL DEFAULT 1,
    added_by        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_cam_type ON cameras(camera_type);

-- ---------------------------------------------------------------------
-- 5. camera_status_logs
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS camera_status_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    camera_id       INTEGER NOT NULL REFERENCES cameras(id) ON DELETE CASCADE,
    event_type      TEXT    NOT NULL CHECK (event_type IN
                        ('online','offline','error','started','stopped','reconnecting')),
    message         TEXT    NOT NULL DEFAULT '',
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_csl_camera ON camera_status_logs(camera_id, created_at);

-- ---------------------------------------------------------------------
-- 6. sightings
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sightings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_code     TEXT    NOT NULL UNIQUE,             -- e.g. SG-2026-0001
    missing_person_id INTEGER REFERENCES missing_persons(id) ON DELETE SET NULL,
    submitted_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,   -- NULL = anonymous public
    reporter_name   TEXT    NOT NULL DEFAULT '',
    reporter_phone  TEXT    NOT NULL DEFAULT '',
    reporter_email  TEXT    NOT NULL DEFAULT '',
    location        TEXT    NOT NULL,
    seen_at         TEXT    NOT NULL,                    -- ISO datetime provided by reporter
    description     TEXT    NOT NULL DEFAULT '',
    image_path      TEXT    NOT NULL DEFAULT '',         -- relative path under uploads/
    source          TEXT    NOT NULL DEFAULT 'public'
                    CHECK (source IN ('public','investigator','family')),
    ip_address      TEXT    NOT NULL DEFAULT '',
    status          TEXT    NOT NULL DEFAULT 'new'
                    CHECK (status IN ('new','under_review','verified','rejected')),
    reviewed_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    review_remarks  TEXT    NOT NULL DEFAULT '',
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_sight_status ON sightings(status);
CREATE INDEX IF NOT EXISTS idx_sight_mp     ON sightings(missing_person_id);

-- ---------------------------------------------------------------------
-- 7. detections  (one row per candidate candidate-person-track event)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS detections (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    camera_id       INTEGER NOT NULL REFERENCES cameras(id) ON DELETE CASCADE,
    missing_person_id INTEGER NOT NULL REFERENCES missing_persons(id) ON DELETE CASCADE,
    matched_image_id  INTEGER REFERENCES missing_person_images(id) ON DELETE SET NULL,
    crop_path       TEXT    NOT NULL DEFAULT '',         -- relative path under uploads/detections/
    frame_path      TEXT    NOT NULL DEFAULT '',
    box_x1          REAL, box_y1 REAL, box_x2 REAL, box_y2 REAL,
    detection_confidence REAL NOT NULL DEFAULT 0,      -- YOLO person confidence
    similarity_score     REAL NOT NULL DEFAULT 0,      -- cosine similarity 0..1
    embedding_available  INTEGER NOT NULL DEFAULT 0,
    source          TEXT    NOT NULL DEFAULT 'camera' CHECK (source IN ('camera','upload','sighting')),
    sighting_id     INTEGER REFERENCES sightings(id) ON DELETE SET NULL,
    status          TEXT    NOT NULL DEFAULT 'new_candidate'
                    CHECK (status IN ('new_candidate','under_review','verified','rejected','escalated')),
    dedupe_key      TEXT    NOT NULL,                    -- camera:person hash for alert dedupe
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_det_camera   ON detections(camera_id, created_at);
CREATE INDEX IF NOT EXISTS idx_det_person   ON detections(missing_person_id);
CREATE INDEX IF NOT EXISTS idx_det_status   ON detections(status);
CREATE INDEX IF NOT EXISTS idx_det_dedupe   ON detections(dedupe_key, created_at);

-- ---------------------------------------------------------------------
-- 8. ai_embeddings  (normalized feature vectors for reference images)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_embeddings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    image_id        INTEGER REFERENCES missing_person_images(id) ON DELETE CASCADE,
    ref_type        TEXT    NOT NULL DEFAULT 'reference'
                    CHECK (ref_type IN ('reference','sighting','detection')),
    ref_id          INTEGER,                                -- row id when ref_type != 'reference'
    model_name      TEXT    NOT NULL,
    vector          TEXT    NOT NULL,       -- float32 -> base64 (normalized)
    dim             INTEGER NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_emb_image ON ai_embeddings(image_id);
CREATE INDEX IF NOT EXISTS idx_emb_ref   ON ai_embeddings(ref_type, ref_id);

-- ---------------------------------------------------------------------
-- 9. verification_records  (audit trail of every human decision)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS verification_records (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    target_type       TEXT NOT NULL CHECK (target_type IN ('detection','sighting','missing_person')),
    target_id         INTEGER NOT NULL,
    decided_by        INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    decision          TEXT NOT NULL CHECK (decision IN
                          ('under_review','verified','rejected','escalated','reopened',
                           'approved','under_investigation','possible_match','found',
                           'closed','archived')),
    previous_status   TEXT NOT NULL DEFAULT '',
    remarks           TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_verif_target ON verification_records(target_type, target_id);

-- ---------------------------------------------------------------------
-- 10. telegram_accounts  (configured chat targets)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS telegram_accounts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    label           TEXT    NOT NULL,
    chat_id         TEXT    NOT NULL,
    account_type    TEXT    NOT NULL DEFAULT 'investigator'
                    CHECK (account_type IN ('investigator','family','channel')),
    user_id         INTEGER REFERENCES users(id) ON DELETE CASCADE,   -- for family-bound chats
    is_verified     INTEGER NOT NULL DEFAULT 0,
    is_enabled      INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_tg_type ON telegram_accounts(account_type);

-- ---------------------------------------------------------------------
-- 11. notification_logs
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notification_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    channel         TEXT    NOT NULL DEFAULT 'telegram',
    target_chat_id  TEXT    NOT NULL DEFAULT '',
    event_type      TEXT    NOT NULL,      -- candidate_alert / sighting / status_change / camera_failure ...
    ref_type        TEXT    NOT NULL DEFAULT '',
    ref_id          INTEGER,
    message_text    TEXT    NOT NULL DEFAULT '',
    status          TEXT    NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','sent','failed','skipped')),
    error_text      TEXT    NOT NULL DEFAULT '',
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_notif_created ON notification_logs(created_at);

-- ---------------------------------------------------------------------
-- 12. activity_logs  (audit trail)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action          TEXT    NOT NULL,
    entity_type     TEXT    NOT NULL DEFAULT '',
    entity_id       INTEGER,
    detail          TEXT    NOT NULL DEFAULT '',
    ip_address      TEXT    NOT NULL DEFAULT '',
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_act_created ON activity_logs(created_at);

-- ---------------------------------------------------------------------
-- 13. device_sessions  (authenticated Android browser camera devices)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS device_sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    token           TEXT    NOT NULL UNIQUE,
    camera_id       INTEGER NOT NULL REFERENCES cameras(id) ON DELETE CASCADE,
    device_label    TEXT    NOT NULL DEFAULT '',
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    ip_address      TEXT    NOT NULL DEFAULT '',
    is_active       INTEGER NOT NULL DEFAULT 1,
    last_frame_at   TEXT,
    frames_received INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    expires_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_dev_token  ON device_sessions(token);
CREATE INDEX IF NOT EXISTS idx_dev_camera ON device_sessions(camera_id);

-- ---------------------------------------------------------------------
-- 14. system_settings  (key/value store)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS system_settings (
    key             TEXT PRIMARY KEY,
    value           TEXT    NOT NULL DEFAULT '',
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
