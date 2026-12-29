-- =====================================================================
-- FindTrack AI - AI-Powered Missing Person Detection & Alert System
-- Local MySQL / MariaDB schema (XAMPP compatible) - SCHEMA V2
--
-- V2 additions (public portal + Telegram channel):
--   * Clear case statuses: DRAFT, PENDING_APPROVAL, ACTIVE_MISSING,
--     SIGHTING_RECEIVED, UNDER_REVIEW, PENDING_VERIFICATION,
--     VERIFIED_FOUND, CLOSED
--   * Public directory fields on missing_person_cases (approval + fields)
--   * Public sighting submissions (reference codes, reporter details)
--   * telegram_settings (channel config) + telegram_publications
--     (channel announcement log with duplicate prevention)
--
-- Import with (XAMPP):
--   C:\xampp\mysql\bin\mysql.exe -u root --password= < C:\FindTrackAI\database\findtrack.sql
-- Existing installation (old V1 database)? Import database\migration_v2.sql instead.
-- (install.bat runs this automatically through scripts\db_setup.py)
--
-- NOTE: Images and videos are intentionally NOT stored in the database.
-- Only metadata lives here - media files live under C:\FindTrackAI\storage\private
-- =====================================================================

CREATE DATABASE IF NOT EXISTS findtrack CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE findtrack;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS telegram_publications;
DROP TABLE IF EXISTS telegram_settings;
DROP TABLE IF EXISTS camera_access_logs;
DROP TABLE IF EXISTS consent_records;
DROP TABLE IF EXISTS audit_logs;
DROP TABLE IF EXISTS case_status_history;
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS telegram_verification_codes;
DROP TABLE IF EXISTS telegram_accounts;
DROP TABLE IF EXISTS investigation_assignments;
DROP TABLE IF EXISTS review_decisions;
DROP TABLE IF EXISTS ai_match_candidates;
DROP TABLE IF EXISTS ai_analysis;
DROP TABLE IF EXISTS ai_jobs;
DROP TABLE IF EXISTS sightings;
DROP TABLE IF EXISTS media_files;
DROP TABLE IF EXISTS source_permissions;
DROP TABLE IF EXISTS camera_sessions;
DROP TABLE IF EXISTS camera_sources;
DROP TABLE IF EXISTS family_case_links;
DROP TABLE IF EXISTS missing_person_cases;
DROP TABLE IF EXISTS user_roles;
DROP TABLE IF EXISTS roles;
DROP TABLE IF EXISTS users;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------
-- 1. USERS AND ROLES
-- ---------------------------------------------------------------
CREATE TABLE users (
  id            INT UNSIGNED     NOT NULL AUTO_INCREMENT,
  username      VARCHAR(50)      NOT NULL,
  email         VARCHAR(120)     NOT NULL,
  full_name     VARCHAR(120)     NOT NULL,
  password_hash VARCHAR(255)     NOT NULL,
  is_active     TINYINT(1)       NOT NULL DEFAULT 1,
  created_at    DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  last_login_at DATETIME         NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_username (username),
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB;

CREATE TABLE roles (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name        VARCHAR(40)  NOT NULL,
  description VARCHAR(200) NOT NULL DEFAULT '',
  PRIMARY KEY (id),
  UNIQUE KEY uq_roles_name (name)
) ENGINE=InnoDB;

CREATE TABLE user_roles (
  user_id INT UNSIGNED NOT NULL,
  role_id INT UNSIGNED NOT NULL,
  PRIMARY KEY (user_id, role_id),
  CONSTRAINT fk_ur_user FOREIGN KEY (user_id) REFERENCES users (id),
  CONSTRAINT fk_ur_role FOREIGN KEY (role_id) REFERENCES roles (id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 2. MISSING PERSON CASES
-- ---------------------------------------------------------------
CREATE TABLE missing_person_cases (
  id                  INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  case_code           VARCHAR(20)   NOT NULL,
  person_full_name    VARCHAR(120)  NOT NULL,
  person_age          TINYINT UNSIGNED NULL,
  person_gender       ENUM('MALE','FEMALE','OTHER','UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
  person_description  TEXT          NULL,
  last_seen_location  VARCHAR(255)  NULL,
  last_seen_lat       DECIMAL(10,7) NULL,
  last_seen_lng       DECIMAL(10,7) NULL,
  last_seen_datetime  DATETIME      NULL,
  -- Case lifecycle (V2). DRAFT/PENDING_APPROVAL only authorized users may
  -- change them; VERIFIED_FOUND requires human verification of a candidate.
  status              ENUM('DRAFT','PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED',
                           'UNDER_REVIEW','PENDING_VERIFICATION','VERIFIED_FOUND','CLOSED')
                      NOT NULL DEFAULT 'DRAFT',
  -- Public "Found & Reunited" wall (homepage): date the case was resolved and
  -- whether the name may be shown publicly (officer controlled, family consent).
  resolved_at         DATETIME      NULL,
  is_public_success   TINYINT(1)    NOT NULL DEFAULT 0,
  -- Public directory approval (V2): only approved cases appear on
  -- /public/missing-persons.php with the fields approved in public_fields.
  is_public           TINYINT(1)    NOT NULL DEFAULT 0,
  public_approved_by  INT UNSIGNED  NULL,
  public_approved_at  DATETIME      NULL,
  public_fields       SET('AGE','GENDER') NOT NULL DEFAULT '',
  public_description  TEXT          NULL,
  created_by          INT UNSIGNED  NULL,
  assigned_officer    INT UNSIGNED  NULL,
  created_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cases_code (case_code),
  KEY idx_cases_status (status),
  KEY idx_cases_public (is_public, status),
  CONSTRAINT fk_cases_creator  FOREIGN KEY (created_by)       REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_cases_officer  FOREIGN KEY (assigned_officer) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE family_case_links (
  id                              INT UNSIGNED NOT NULL AUTO_INCREMENT,
  case_id                         INT UNSIGNED NOT NULL,
  user_id                         INT UNSIGNED NOT NULL,
  relationship                    VARCHAR(60)  NOT NULL DEFAULT 'RELATIVE',
  is_authorized_for_notifications TINYINT(1)   NOT NULL DEFAULT 0,
  linked_at                       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_fcl_case_user (case_id, user_id),
  CONSTRAINT fk_fcl_case FOREIGN KEY (case_id) REFERENCES missing_person_cases (id),
  CONSTRAINT fk_fcl_user FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 3. CAMERAS AND SESSIONS
-- ---------------------------------------------------------------
CREATE TABLE camera_sources (
  id            VARCHAR(36)  NOT NULL,
  camera_code   VARCHAR(20)  NOT NULL,
  name          VARCHAR(120) NOT NULL,
  type          ENUM('LAPTOP_WEBCAM','PHONE_BROWSER','EXTERNAL_USB','UPLOADED_MEDIA','OTHER') NOT NULL DEFAULT 'OTHER',
  owner_user_id INT UNSIGNED NULL,
  location_label VARCHAR(255) NULL,
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  registered_by INT UNSIGNED NULL,
  notes         VARCHAR(500) NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cameras_code (camera_code),
  CONSTRAINT fk_cam_owner FOREIGN KEY (owner_user_id) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_cam_regby FOREIGN KEY (registered_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE camera_sessions (
  id            VARCHAR(36)  NOT NULL,
  camera_id     VARCHAR(36)  NOT NULL,
  user_id       INT UNSIGNED NULL,
  started_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ended_at      DATETIME     NULL,
  status        ENUM('ACTIVE','CLOSED','ABORTED') NOT NULL DEFAULT 'ACTIVE',
  consent_given TINYINT(1)   NOT NULL DEFAULT 0,
  client_info   VARCHAR(500) NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_sessions_camera (camera_id, status),
  CONSTRAINT fk_sess_camera FOREIGN KEY (camera_id) REFERENCES camera_sources (id),
  CONSTRAINT fk_sess_user   FOREIGN KEY (user_id)   REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE source_permissions (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  camera_id  VARCHAR(36)  NOT NULL,
  user_id    INT UNSIGNED NOT NULL,
  permission ENUM('VIEW','OPERATE','MANAGE') NOT NULL,
  granted_by INT UNSIGNED NULL,
  granted_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sp_camera_user_perm (camera_id, user_id, permission),
  CONSTRAINT fk_sp_camera FOREIGN KEY (camera_id) REFERENCES camera_sources (id) ON DELETE CASCADE,
  CONSTRAINT fk_sp_user   FOREIGN KEY (user_id)   REFERENCES users (id),
  CONSTRAINT fk_sp_grant  FOREIGN KEY (granted_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 4. MEDIA (metadata only - files live on disk)
--    is_public=1 marks a photo approved for publication on the public
--    directory (served by media.php WITHOUT login, only when the owning
--    case is also public).
-- ---------------------------------------------------------------
CREATE TABLE media_files (
  id                INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  file_uuid         VARCHAR(36)   NOT NULL,
  kind              ENUM('CASE_REFERENCE','SIGHTING_PHOTO','SIGHTING_VIDEO','CROP_CANDIDATE','OTHER') NOT NULL,
  case_id           INT UNSIGNED  NULL,
  storage_path      VARCHAR(500)  NOT NULL,
  original_filename VARCHAR(255)  NOT NULL DEFAULT '',
  mime_type         VARCHAR(80)   NOT NULL DEFAULT '',
  file_size_bytes   BIGINT UNSIGNED NOT NULL DEFAULT 0,
  sha256            CHAR(64)      NULL,
  is_public         TINYINT(1)    NOT NULL DEFAULT 0,
  uploaded_by       INT UNSIGNED  NULL,
  created_at        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_media_uuid (file_uuid),
  KEY idx_media_case (case_id, kind),
  CONSTRAINT fk_media_case FOREIGN KEY (case_id) REFERENCES missing_person_cases (id) ON DELETE SET NULL,
  CONSTRAINT fk_media_user FOREIGN KEY (uploaded_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 5. SIGHTINGS (incl. public no-login submissions, V2)
--    reference_code  : public submission reference number SIGHT-YYYY-NNNNNN
--    reporter_*      : optional contact of a public reporter (PRIVATE,
--                      never rendered on public pages)
-- ---------------------------------------------------------------
CREATE TABLE sightings (
  id                INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  case_id           INT UNSIGNED  NOT NULL,
  reported_by       INT UNSIGNED  NULL,
  source_type       ENUM('CAMERA_CAPTURE','PHOTO_UPLOAD','VIDEO_UPLOAD','MANUAL_REPORT','PUBLIC_WEB') NOT NULL,
  camera_id         VARCHAR(36)   NULL,
  camera_session_id VARCHAR(36)   NULL,
  location_label    VARCHAR(255)  NULL,
  lat               DECIMAL(10,7) NULL,
  lng               DECIMAL(10,7) NULL,
  occurred_at       DATETIME      NULL,
  notes             TEXT          NULL,
  status            ENUM('PENDING_REVIEW','UNDER_REVIEW','VERIFIED','REJECTED') NOT NULL DEFAULT 'PENDING_REVIEW',
  reference_code    VARCHAR(24)   NULL,
  reporter_name     VARCHAR(120)  NULL,
  reporter_contact  VARCHAR(160)  NULL,
  reporter_ip       VARCHAR(45)   NULL,
  media_file_id     INT UNSIGNED  NULL,
  created_at        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sight_ref (reference_code),
  KEY idx_sight_case (case_id, status),
  CONSTRAINT fk_sight_case   FOREIGN KEY (case_id)           REFERENCES missing_person_cases (id),
  CONSTRAINT fk_sight_user   FOREIGN KEY (reported_by)       REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_sight_camera FOREIGN KEY (camera_id)         REFERENCES camera_sources (id) ON DELETE SET NULL,
  CONSTRAINT fk_sight_sess   FOREIGN KEY (camera_session_id) REFERENCES camera_sessions (id) ON DELETE SET NULL,
  CONSTRAINT fk_sight_media  FOREIGN KEY (media_file_id)     REFERENCES media_files (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 6. AI JOBS AND RESULTS
-- ---------------------------------------------------------------
CREATE TABLE ai_jobs (
  id               VARCHAR(64) NOT NULL,
  job_type         ENUM('INDEX_REFERENCE','PROCESS_IMAGE','PROCESS_VIDEO') NOT NULL,
  case_id          INT UNSIGNED NULL,
  sighting_id      INT UNSIGNED NULL,
  status           ENUM('QUEUED','PROCESSING','COMPLETED','FAILED') NOT NULL DEFAULT 'QUEUED',
  progress_message VARCHAR(255) NULL,
  result_json      MEDIUMTEXT   NULL,
  error_message    TEXT         NULL,
  submitted_by     INT UNSIGNED NULL,
  created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  completed_at     DATETIME     NULL,
  PRIMARY KEY (id),
  KEY idx_jobs_sighting (sighting_id, status),
  KEY idx_jobs_status (status),
  CONSTRAINT fk_jobs_case     FOREIGN KEY (case_id)     REFERENCES missing_person_cases (id) ON DELETE SET NULL,
  CONSTRAINT fk_jobs_sighting FOREIGN KEY (sighting_id) REFERENCES sightings (id) ON DELETE SET NULL,
  CONSTRAINT fk_jobs_user     FOREIGN KEY (submitted_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE ai_analysis (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  job_id           VARCHAR(64) NOT NULL,
  case_id          INT UNSIGNED NULL,
  sighting_id      INT UNSIGNED NULL,
  frames_analyzed  INT UNSIGNED NOT NULL DEFAULT 0,
  persons_detected INT UNSIGNED NOT NULL DEFAULT 0,
  feature_method   VARCHAR(50)  NOT NULL DEFAULT '',
  device_used      VARCHAR(20)  NOT NULL DEFAULT '',
  processing_ms    INT UNSIGNED NOT NULL DEFAULT 0,
  created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_analysis_job (job_id),
  CONSTRAINT fk_an_job      FOREIGN KEY (job_id)      REFERENCES ai_jobs (id) ON DELETE CASCADE,
  CONSTRAINT fk_an_case     FOREIGN KEY (case_id)     REFERENCES missing_person_cases (id) ON DELETE SET NULL,
  CONSTRAINT fk_an_sighting FOREIGN KEY (sighting_id) REFERENCES sightings (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE ai_match_candidates (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  job_id             VARCHAR(64)  NOT NULL,
  case_id            INT UNSIGNED NOT NULL,
  sighting_id        INT UNSIGNED NULL,
  reference_media_id INT UNSIGNED NULL,
  crop_media_id      INT UNSIGNED NULL,
  similarity         DECIMAL(6,4) NOT NULL DEFAULT 0,
  is_above_threshold TINYINT(1)   NOT NULL DEFAULT 0,
  frame_ts_seconds   DECIMAL(8,3) NULL,
  bbox_x1            SMALLINT UNSIGNED NULL,
  bbox_y1            SMALLINT UNSIGNED NULL,
  bbox_x2            SMALLINT UNSIGNED NULL,
  bbox_y2            SMALLINT UNSIGNED NULL,
  review_status      ENUM('PENDING_REVIEW','VERIFIED','REJECTED') NOT NULL DEFAULT 'PENDING_REVIEW',
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_cand_case (case_id, review_status),
  KEY idx_cand_sighting (sighting_id, review_status),
  CONSTRAINT fk_cand_job      FOREIGN KEY (job_id)             REFERENCES ai_jobs (id) ON DELETE CASCADE,
  CONSTRAINT fk_cand_case     FOREIGN KEY (case_id)            REFERENCES missing_person_cases (id),
  CONSTRAINT fk_cand_sighting FOREIGN KEY (sighting_id)        REFERENCES sightings (id) ON DELETE SET NULL,
  CONSTRAINT fk_cand_refmedia FOREIGN KEY (reference_media_id) REFERENCES media_files (id) ON DELETE SET NULL,
  CONSTRAINT fk_cand_cropmedia FOREIGN KEY (crop_media_id)     REFERENCES media_files (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE review_decisions (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  candidate_id BIGINT UNSIGNED NOT NULL,
  reviewer_id INT UNSIGNED    NOT NULL,
  decision    ENUM('VERIFIED','REJECTED') NOT NULL,
  reason      VARCHAR(500)    NULL,
  decided_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_rd_candidate (candidate_id),
  CONSTRAINT fk_rd_candidate FOREIGN KEY (candidate_id) REFERENCES ai_match_candidates (id) ON DELETE CASCADE,
  CONSTRAINT fk_rd_reviewer  FOREIGN KEY (reviewer_id)  REFERENCES users (id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 7. INVESTIGATION ASSIGNMENTS
-- ---------------------------------------------------------------
CREATE TABLE investigation_assignments (
  id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
  case_id      INT UNSIGNED NOT NULL,
  officer_id   INT UNSIGNED NOT NULL,
  assigned_by  INT UNSIGNED NULL,
  assigned_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  unassigned_at DATETIME    NULL,
  PRIMARY KEY (id),
  KEY idx_ia_case (case_id),
  KEY idx_ia_officer (officer_id),
  CONSTRAINT fk_ia_case     FOREIGN KEY (case_id)     REFERENCES missing_person_cases (id),
  CONSTRAINT fk_ia_officer  FOREIGN KEY (officer_id)  REFERENCES users (id),
  CONSTRAINT fk_ia_assigned FOREIGN KEY (assigned_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 8. TELEGRAM
-- ---------------------------------------------------------------
CREATE TABLE telegram_accounts (
  id        INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id   INT UNSIGNED NOT NULL,
  chat_id   VARCHAR(32)  NOT NULL,
  username  VARCHAR(64)  NULL,
  is_active TINYINT(1)   NOT NULL DEFAULT 1,
  linked_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tg_user  (user_id),
  UNIQUE KEY uq_tg_chat  (chat_id),
  CONSTRAINT fk_tg_user FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE=InnoDB;

CREATE TABLE telegram_verification_codes (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id    INT UNSIGNED NOT NULL,
  code       VARCHAR(10)  NOT NULL,
  expires_at DATETIME     NOT NULL,
  used_at    DATETIME     NULL,
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tvc_code (code),
  CONSTRAINT fk_tvc_user FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE=InnoDB;

-- Admin-configured Telegram options (V2). The bot token may also live here
-- (write-only from the admin UI, never rendered back); the .env token is the
-- preferred location and is used as fallback.
CREATE TABLE telegram_settings (
  setting_key   VARCHAR(60)  NOT NULL,
  setting_value VARCHAR(255) NOT NULL DEFAULT '',
  updated_by    INT UNSIGNED NULL,
  updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (setting_key),
  CONSTRAINT fk_tset_user FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Public channel announcement queue + log (V2).
-- UNIQUE (case_id, announcement_type) guarantees one MISSING_ALERT and one
-- FOUND_ALERT per case -> duplicate announcements are impossible.
CREATE TABLE telegram_publications (
  id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  case_id             INT UNSIGNED NULL,
  announcement_type   ENUM('MISSING_ALERT','FOUND_ALERT','TEST_CHANNEL') NOT NULL,
  caption             TEXT NOT NULL,
  media_file_id       INT UNSIGNED NULL,
  status              ENUM('PENDING','SENT','FAILED','SKIPPED') NOT NULL DEFAULT 'PENDING',
  telegram_message_id VARCHAR(32)  NULL,
  attempts            INT UNSIGNED NOT NULL DEFAULT 0,
  last_error          TEXT         NULL,
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sent_at             DATETIME     NULL,
  updated_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pub_case_type (case_id, announcement_type),
  KEY idx_pub_status (status),
  CONSTRAINT fk_pub_case  FOREIGN KEY (case_id) REFERENCES missing_person_cases (id) ON DELETE CASCADE,
  CONSTRAINT fk_pub_media FOREIGN KEY (media_file_id) REFERENCES media_files (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 9. NOTIFICATIONS (private, per-user)
-- ---------------------------------------------------------------
CREATE TABLE notifications (
  id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id             INT UNSIGNED NULL,
  telegram_account_id INT UNSIGNED NULL,
  channel             ENUM('TELEGRAM','IN_APP') NOT NULL,
  event_type          ENUM('CANDIDATE_VERIFIED','CASE_STATUS_CHANGED','ACCOUNT_LINKED','TEST_MESSAGE',
                           'SIGHTING_SUBMITTED','NEW_CANDIDATE_SIGHTING','VERIFIED_FOUND') NOT NULL,
  subject             VARCHAR(200) NOT NULL DEFAULT '',
  payload_json        TEXT         NULL,
  status              ENUM('PENDING','SENT','FAILED','SKIPPED') NOT NULL DEFAULT 'PENDING',
  error_message       TEXT         NULL,
  sent_at             DATETIME     NULL,
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_notif_status (channel, status),
  KEY idx_notif_user (user_id),
  CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_notif_tg   FOREIGN KEY (telegram_account_id) REFERENCES telegram_accounts (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- 10. HISTORY, AUDIT, CONSENT, CAMERA LOGS
-- ---------------------------------------------------------------
CREATE TABLE case_status_history (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  case_id    INT UNSIGNED NOT NULL,
  old_status VARCHAR(40)  NULL,
  new_status VARCHAR(40)  NOT NULL,
  changed_by INT UNSIGNED NULL,
  note       VARCHAR(500) NULL,
  changed_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_csh_case (case_id, changed_at),
  CONSTRAINT fk_csh_case    FOREIGN KEY (case_id)    REFERENCES missing_person_cases (id) ON DELETE CASCADE,
  CONSTRAINT fk_csh_changer FOREIGN KEY (changed_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE audit_logs (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id      INT UNSIGNED NULL,
  action       VARCHAR(100) NOT NULL,
  entity_type  VARCHAR(50)  NOT NULL DEFAULT '',
  entity_id    VARCHAR(64)  NOT NULL DEFAULT '',
  details_json TEXT         NULL,
  ip_address   VARCHAR(45)  NOT NULL DEFAULT '',
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_audit_action (action),
  KEY idx_audit_time (created_at),
  KEY idx_audit_user (user_id),
  CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE consent_records (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id       INT UNSIGNED NULL,
  consent_type  ENUM('CAMERA_CAPTURE','SIGHTING_SUBMISSION','DATA_PROCESSING','REFERENCE_UPLOAD','PUBLIC_PROFILE') NOT NULL,
  case_id       INT UNSIGNED NULL,
  reference_text VARCHAR(1000) NOT NULL DEFAULT '',
  ip_address    VARCHAR(45)  NOT NULL DEFAULT '',
  given_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_consent_user (user_id, consent_type),
  CONSTRAINT fk_consent_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_consent_case FOREIGN KEY (case_id) REFERENCES missing_person_cases (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE camera_access_logs (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  camera_id  VARCHAR(36)  NULL,
  session_id VARCHAR(36)  NULL,
  user_id    INT UNSIGNED NULL,
  action     ENUM('SESSION_START','SESSION_END','CAPTURE_PHOTO','RECORD_VIDEO','UPLOAD','VIEW') NOT NULL,
  details_json TEXT       NULL,
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_cal_camera (camera_id, created_at),
  KEY idx_cal_session (session_id),
  CONSTRAINT fk_cal_camera  FOREIGN KEY (camera_id)  REFERENCES camera_sources (id) ON DELETE SET NULL,
  CONSTRAINT fk_cal_session FOREIGN KEY (session_id) REFERENCES camera_sessions (id) ON DELETE SET NULL,
  CONSTRAINT fk_cal_user    FOREIGN KEY (user_id)    REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- SEED: ROLES (required)
-- ---------------------------------------------------------------
INSERT INTO roles (id, name, description) VALUES
  (1, 'ADMIN',               'Full system access: user management, case management, AI review, public approval, Telegram channel'),
  (2, 'INVESTIGATION_OFFICER','Reviews AI candidate matches, verifies sightings and marks cases VERIFIED_FOUND'),
  (3, 'FAMILY_MEMBER',       'Authorized family member of a missing person case (limited, privacy-safe view)');

-- ---------------------------------------------------------------
-- SEED: DEFAULT ADMIN  (created by installer - CHANGE THE PASSWORD!)
--   username: admin
--   password: Admin@12345
-- ---------------------------------------------------------------
INSERT INTO users (username, email, full_name, password_hash, is_active) VALUES
  ('admin', 'admin@findtrack.local', 'System Administrator',
   '$2y$10$wJMbzqzFw8vw9MN3mM0ha.xsqpUbtYV.gAYClZMbJdxZlBXwUp5D6', 1);

INSERT INTO user_roles (user_id, role_id) VALUES (1, 1);
