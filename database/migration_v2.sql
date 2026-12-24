-- =====================================================================
-- FindTrack AI - MIGRATION V1 -> V2 (run this on an EXISTING database)
--
-- Adds (see the V2 notes at the top of findtrack.sql):
--   * New clear case statuses (old values are mapped, no data lost)
--   * Public directory approval columns on missing_person_cases
--   * Public sighting submission columns on sightings (+ reference codes)
--   * is_public flag on media_files (approved public case photo)
--   * telegram_settings + telegram_publications tables
--   * Extended notification / consent event types
--
-- Import with (XAMPP MariaDB):
--   C:\xampp\mysql\bin\mysql.exe -u root --password= findtrack < C:\FindTrackAI\database\migration_v2.sql
--
-- MariaDB supports ADD COLUMN IF NOT EXISTS / CREATE TABLE IF NOT EXISTS,
-- so this file is safe to run more than once. On plain MySQL 8 the
-- IF NOT EXISTS forms are not supported - run this file only once.
-- =====================================================================
USE findtrack;

-- ---------------------------------------------------------------
-- 1. CASE STATUSES: widen -> map -> narrow (classic 3-stage ENUM move)
-- ---------------------------------------------------------------
ALTER TABLE missing_person_cases
  MODIFY COLUMN status ENUM('OPEN','INVESTIGATING','SIGHTING_PENDING_REVIEW','MATCH_VERIFIED','CLOSED_FOUND','CLOSED_UNRESOLVED',
                            'DRAFT','PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED','UNDER_REVIEW',
                            'PENDING_VERIFICATION','VERIFIED_FOUND','CLOSED')
  NOT NULL DEFAULT 'OPEN';

UPDATE missing_person_cases SET status = 'ACTIVE_MISSING'     WHERE status IN ('OPEN','INVESTIGATING');
UPDATE missing_person_cases SET status = 'SIGHTING_RECEIVED'  WHERE status = 'SIGHTING_PENDING_REVIEW';
UPDATE missing_person_cases SET status = 'VERIFIED_FOUND',
       resolved_at = COALESCE(resolved_at, NOW())             WHERE status = 'MATCH_VERIFIED';
UPDATE missing_person_cases SET status = 'CLOSED'             WHERE status IN ('CLOSED_FOUND','CLOSED_UNRESOLVED');

ALTER TABLE missing_person_cases
  MODIFY COLUMN status ENUM('DRAFT','PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED',
                            'UNDER_REVIEW','PENDING_VERIFICATION','VERIFIED_FOUND','CLOSED')
  NOT NULL DEFAULT 'DRAFT';

-- ---------------------------------------------------------------
-- 2. PUBLIC DIRECTORY COLUMNS ON CASES
-- ---------------------------------------------------------------
ALTER TABLE missing_person_cases
  ADD COLUMN IF NOT EXISTS is_public          TINYINT(1)   NOT NULL DEFAULT 0 AFTER is_public_success,
  ADD COLUMN IF NOT EXISTS public_approved_by INT UNSIGNED NULL AFTER is_public,
  ADD COLUMN IF NOT EXISTS public_approved_at DATETIME     NULL AFTER public_approved_by,
  ADD COLUMN IF NOT EXISTS public_fields      SET('AGE','GENDER') NOT NULL DEFAULT '' AFTER public_approved_at,
  ADD COLUMN IF NOT EXISTS public_description TEXT         NULL AFTER public_fields;

-- Cases already published on the "Found & Reunited" wall are public too
UPDATE missing_person_cases
   SET is_public = 1, public_approved_at = COALESCE(public_approved_at, resolved_at, NOW())
 WHERE is_public_success = 1 AND resolved_at IS NOT NULL AND is_public = 0;

-- ---------------------------------------------------------------
-- 3. SIGHTINGS: public submission support
-- ---------------------------------------------------------------
ALTER TABLE sightings
  MODIFY COLUMN source_type ENUM('CAMERA_CAPTURE','PHOTO_UPLOAD','VIDEO_UPLOAD','MANUAL_REPORT','PUBLIC_WEB') NOT NULL;

ALTER TABLE sightings
  ADD COLUMN IF NOT EXISTS reference_code   VARCHAR(24)  NULL AFTER status,
  ADD COLUMN IF NOT EXISTS reporter_name    VARCHAR(120) NULL AFTER reference_code,
  ADD COLUMN IF NOT EXISTS reporter_contact VARCHAR(160) NULL AFTER reporter_name,
  ADD COLUMN IF NOT EXISTS reporter_ip      VARCHAR(45)  NULL AFTER reporter_contact;

-- Reference codes for sightings submitted before the upgrade
UPDATE sightings
   SET reference_code = CONCAT('SIGHT-', DATE_FORMAT(created_at, '%Y'), '-', LPAD(id, 6, '0'))
 WHERE reference_code IS NULL;

-- ---------------------------------------------------------------
-- 4. MEDIA: approved-public flag for directory photos
-- ---------------------------------------------------------------
ALTER TABLE media_files
  ADD COLUMN IF NOT EXISTS is_public TINYINT(1) NOT NULL DEFAULT 0 AFTER sha256;

-- ---------------------------------------------------------------
-- 5. NOTIFICATIONS: new private notification event types
-- ---------------------------------------------------------------
ALTER TABLE notifications
  MODIFY COLUMN event_type ENUM('CANDIDATE_VERIFIED','CASE_STATUS_CHANGED','ACCOUNT_LINKED','TEST_MESSAGE',
                                'SIGHTING_SUBMITTED','NEW_CANDIDATE_SIGHTING','VERIFIED_FOUND') NOT NULL;

-- ---------------------------------------------------------------
-- 6. CONSENT RECORDS: public profile consent
-- ---------------------------------------------------------------
ALTER TABLE consent_records
  MODIFY COLUMN consent_type ENUM('CAMERA_CAPTURE','SIGHTING_SUBMISSION','DATA_PROCESSING','REFERENCE_UPLOAD','PUBLIC_PROFILE') NOT NULL;

-- ---------------------------------------------------------------
-- 7. TELEGRAM: settings + public channel publication queue/log
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS telegram_settings (
  setting_key   VARCHAR(60)  NOT NULL,
  setting_value VARCHAR(255) NOT NULL DEFAULT '',
  updated_by    INT UNSIGNED NULL,
  updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (setting_key),
  CONSTRAINT fk_tset_user FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS telegram_publications (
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
-- 8. Index for the public directory listing
-- ---------------------------------------------------------------
ALTER TABLE missing_person_cases
  ADD INDEX IF NOT EXISTS idx_cases_public (is_public, status);
