-- =====================================================================
-- FindTrack AI - OPTIONAL fictional demo data (SCHEMA V2)
-- Safe to import for the college demonstration. ALL data below is
-- fictional and generated for demo purposes only. No real persons.
--
--   C:\xampp\mysql\bin\mysql.exe -u root --password= < C:\FindTrackAI\database\seed_demo.sql
--
-- Demo logins (CHANGE AFTER DEMO):
--   admin    / Admin@12345     (ADMIN, from findtrack.sql)
--   officer1 / Officer@12345   (INVESTIGATION_OFFICER)
--   family1  / Family@12345    (FAMILY_MEMBER)
--
-- Demo content:
--   FT-DEMO-0001  ACTIVE_MISSING  public in the directory (name/age/gender)
--   FT-DEMO-0002  CLOSED          found + published on the wall
--   FT-DEMO-0003  VERIFIED_FOUND  found + published + FOUND_ALERT sent
--   FT-DEMO-0004  CLOSED          found + published on the wall
--   FT-DEMO-0005  ACTIVE_MISSING  private case (never in the directory)
-- =====================================================================
USE findtrack;

-- Fictional investigation officer + family member ---------------------------------
INSERT INTO users (username, email, full_name, password_hash, is_active) VALUES
  ('officer1', 'officer1@findtrack.local', 'Insp. Meera Nair',
   '$2y$10$Og/Osa/g9/VEedv8Mdb14OZssuPWnavdLmsvaNvU3o8yKY2eHXpG6', 1),
  ('family1', 'family1@findtrack.local', 'Rohit Kulkarni',
   '$2y$10$Ab5C4r1QUJ8659WkBUrZiuFsnMa6wUFVxRB3KFuecbvDgaKFdWeG2', 1);

INSERT INTO user_roles (user_id, role_id)
SELECT u.id, 2 FROM users u WHERE u.username = 'officer1';
INSERT INTO user_roles (user_id, role_id)
SELECT u.id, 3 FROM users u WHERE u.username = 'family1';

-- Fictional missing person case (public in the directory) --------------------------
INSERT INTO missing_person_cases
  (case_code, person_full_name, person_age, person_gender, person_description,
   last_seen_location, last_seen_lat, last_seen_lng, last_seen_datetime, status,
   is_public, public_approved_by, public_approved_at, public_fields, public_description,
   created_by, assigned_officer)
VALUES
  ('FT-DEMO-0001', 'Arjun Kulkarni', 24, 'MALE',
   'FICTIONAL DEMO PERSON. Height approx 175 cm, athletic build, short black hair. Was wearing a blue hoodie and grey jeans (fictional description).',
   'Rampur City Park main gate (fictional)', 28.6139000, 77.2090000, '2025-11-02 17:30:00',
   'ACTIVE_MISSING',
   1, (SELECT id FROM users WHERE username='admin'), NOW(), 'AGE,GENDER',
   'Last seen leaving the city park in the evening. Family is searching actively; any information helps.',
   (SELECT id FROM users WHERE username='admin'),
   (SELECT id FROM users WHERE username='officer1'));

-- Family link (authorized for notifications) --------------------------------------
INSERT INTO family_case_links (case_id, user_id, relationship, is_authorized_for_notifications)
SELECT c.id, u.id, 'BROTHER', 1
FROM missing_person_cases c, users u
WHERE c.case_code = 'FT-DEMO-0001' AND u.username = 'family1';

-- Investigation assignment ---------------------------------------------------------
INSERT INTO investigation_assignments (case_id, officer_id, assigned_by)
SELECT c.id, u.id, (SELECT id FROM users WHERE username='admin')
FROM missing_person_cases c, users u
WHERE c.case_code = 'FT-DEMO-0001' AND u.username = 'officer1';

-- Default laptop webcam source (registered, not yet used) --------------------------
INSERT INTO camera_sources (id, camera_code, name, type, owner_user_id, location_label, is_active, registered_by, notes)
VALUES (UUID(), 'CAM-0001', 'Demo Laptop Webcam', 'LAPTOP_WEBCAM',
        (SELECT id FROM users WHERE username='admin'), 'Investigation laptop', 1,
        (SELECT id FROM users WHERE username='admin'),
        'Registered for the local demo workflow');

-- Case status history --------------------------------------------------------------
INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note)
SELECT c.id, NULL, 'DRAFT', (SELECT id FROM users WHERE username='family1'), 'Fictional demo case submitted by family'
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0001';
INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note)
SELECT c.id, 'DRAFT', 'ACTIVE_MISSING', (SELECT id FROM users WHERE username='admin'), 'Case approved and activated by admin (demo)'
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0001';

-- =====================================================================
-- FOUND / REUNITED DEMO: three fictional people already found.
-- They appear on the public "Found & Reunited" wall with their names
-- (is_public_success = 1 + resolved_at). All data is fictional.
-- =====================================================================
INSERT INTO missing_person_cases
  (case_code, person_full_name, person_age, person_gender, person_description,
   last_seen_location, last_seen_lat, last_seen_lng, last_seen_datetime, status,
   resolved_at, is_public_success, is_public, public_approved_by, public_approved_at, public_fields, public_description,
   created_by, assigned_officer)
VALUES
  ('FT-DEMO-0002', 'Pooja Sharma', 19, 'FEMALE',
   'FICTIONAL DEMO PERSON. Height approx 162 cm, slim build, long black hair. Was wearing a red kurta and blue jeans (fictional description).',
   'Rampur Inter-State Bus Terminal (fictional)', 28.6219000, 77.2199000, '2025-11-10 19:15:00',
   'CLOSED', '2025-11-21 16:40:00', 1, 1,
   (SELECT id FROM users WHERE username='admin'), '2025-11-12 09:00:00', 'AGE,GENDER',
   'Fictional public description used only while the person was listed as missing.',
   (SELECT id FROM users WHERE username='admin'),
   (SELECT id FROM users WHERE username='officer1')),
  ('FT-DEMO-0003', 'Mohammed Faizan', 31, 'MALE',
   'FICTIONAL DEMO PERSON. Height approx 170 cm, medium build, beard. Was carrying a black backpack (fictional description).',
   'Rampur Railway Station, platform 2 (fictional)', 28.6185000, 77.2150000, '2025-11-28 07:40:00',
   'VERIFIED_FOUND', '2025-12-06 11:15:00', 1, 1,
   (SELECT id FROM users WHERE username='admin'), '2025-11-29 10:00:00', 'AGE,GENDER',
   'Fictional public description used only while the person was listed as missing.',
   (SELECT id FROM users WHERE username='admin'),
   (SELECT id FROM users WHERE username='officer1')),
  ('FT-DEMO-0004', 'Sunita Devi', 47, 'FEMALE',
   'FICTIONAL DEMO PERSON. Height approx 155 cm, glasses, grey hair. Was wearing a green saree (fictional description).',
   'Old Rampur market area (fictional)', 28.6153000, 77.2111000, '2025-12-02 11:20:00',
   'CLOSED', '2025-12-18 09:05:00', 1, 1,
   (SELECT id FROM users WHERE username='admin'), '2025-12-03 08:30:00', 'AGE',
   'Fictional public description used only while the person was listed as missing.',
   (SELECT id FROM users WHERE username='admin'),
   (SELECT id FROM users WHERE username='officer1')),
  ('FT-DEMO-0005', 'Vikram Rathore', 36, 'MALE',
   'FICTIONAL DEMO PERSON. Height approx 178 cm, athletic build, tattoo on left forearm (fictional description).',
   'Rampur City Stadium gate 3 (fictional)', 28.6080000, 77.2050000, '2025-12-19 18:50:00',
   'ACTIVE_MISSING', NULL, 0, 0,
   NULL, NULL, '',
   NULL,
   (SELECT id FROM users WHERE username='admin'),
   (SELECT id FROM users WHERE username='officer1'));

-- Officers assigned to the new cases -----------------------------------------------
INSERT INTO investigation_assignments (case_id, officer_id, assigned_by)
SELECT c.id, u.id, (SELECT id FROM users WHERE username='admin')
FROM missing_person_cases c, users u
WHERE u.username = 'officer1'
  AND c.case_code IN ('FT-DEMO-0002','FT-DEMO-0003','FT-DEMO-0004','FT-DEMO-0005');

-- Status history (realistic fictional dates, V2 statuses) ---------------------------
INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note, changed_at)
SELECT c.id, NULL, 'DRAFT', (SELECT id FROM users WHERE username='admin'), 'Fictional demo case registered', DATE_SUB(NOW(), INTERVAL 40 DAY)
FROM missing_person_cases c WHERE c.case_code IN ('FT-DEMO-0002','FT-DEMO-0003','FT-DEMO-0004','FT-DEMO-0005');

INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note, changed_at)
SELECT c.id, 'DRAFT', 'ACTIVE_MISSING', (SELECT id FROM users WHERE username='admin'), 'Case approved and activated (demo)', DATE_SUB(NOW(), INTERVAL 38 DAY)
FROM missing_person_cases c WHERE c.case_code IN ('FT-DEMO-0002','FT-DEMO-0003','FT-DEMO-0004');

INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note, changed_at)
SELECT c.id, 'PENDING_VERIFICATION', 'VERIFIED_FOUND', (SELECT id FROM users WHERE username='officer1'),
       'Officer verified the AI match candidate after human review (demo)', DATE_SUB(NOW(), INTERVAL 33 DAY)
FROM missing_person_cases c WHERE c.case_code IN ('FT-DEMO-0002','FT-DEMO-0003','FT-DEMO-0004');

INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note, changed_at)
SELECT c.id, 'VERIFIED_FOUND', 'CLOSED', (SELECT id FROM users WHERE username='officer1'),
       'Person safely reunited with family - case closed (demo)', DATE_SUB(NOW(), INTERVAL 30 DAY)
FROM missing_person_cases c WHERE c.case_code IN ('FT-DEMO-0002','FT-DEMO-0004');

-- Verified public sightings for the found cases ------------------------------------
INSERT INTO sightings (case_id, source_type, location_label, occurred_at, notes, status, reference_code, created_at)
SELECT c.id, 'PHOTO_UPLOAD', 'Rampur Bus Terminal waiting room (fictional)',
       DATE_SUB(NOW(), INTERVAL 34 DAY), 'Photo submitted by a citizen (demo)', 'VERIFIED',
       'SIGHT-2025-000101', DATE_SUB(NOW(), INTERVAL 34 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0002';
INSERT INTO sightings (case_id, source_type, location_label, occurred_at, notes, status, reference_code, created_at)
SELECT c.id, 'MANUAL_REPORT', 'Rampur Railway Station tea stall (fictional)',
       DATE_SUB(NOW(), INTERVAL 31 DAY), 'Reported by a shop owner (demo)', 'VERIFIED',
       'SIGHT-2025-000102', DATE_SUB(NOW(), INTERVAL 31 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0003';
INSERT INTO sightings (case_id, source_type, location_label, occurred_at, notes, status, reference_code, created_at)
SELECT c.id, 'PUBLIC_WEB', 'Old Rampur market lane 4 (fictional)',
       DATE_SUB(NOW(), INTERVAL 20 DAY), 'Public web submission verified after human review (demo)', 'VERIFIED',
       'SIGHT-2025-000103', DATE_SUB(NOW(), INTERVAL 20 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0004';

-- Pending public sighting on the active public case (directory demo) ---------------
INSERT INTO sightings (case_id, source_type, location_label, occurred_at, notes, status, reference_code, created_at)
SELECT c.id, 'PUBLIC_WEB', 'Rampur City Park food court (fictional)',
       DATE_SUB(NOW(), INTERVAL 2 DAY), 'Public sighting awaiting human review (demo)', 'PENDING_REVIEW',
       'SIGHT-2025-000104', DATE_SUB(NOW(), INTERVAL 2 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0001';

-- Seeded AI jobs, verified candidates and human review decisions -------------------
INSERT INTO ai_jobs (id, job_type, case_id, status, progress_message, completed_at, created_at)
SELECT 'demo-job-0002', 'PROCESS_IMAGE', c.id, 'COMPLETED', 'Demo seeded job (image)', DATE_SUB(NOW(), INTERVAL 34 DAY), DATE_SUB(NOW(), INTERVAL 34 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0002';
INSERT INTO ai_jobs (id, job_type, case_id, status, progress_message, completed_at, created_at)
SELECT 'demo-job-0003', 'PROCESS_IMAGE', c.id, 'COMPLETED', 'Demo seeded job (image)', DATE_SUB(NOW(), INTERVAL 31 DAY), DATE_SUB(NOW(), INTERVAL 31 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0003';
INSERT INTO ai_jobs (id, job_type, case_id, status, progress_message, completed_at, created_at)
SELECT 'demo-job-0004', 'PROCESS_IMAGE', c.id, 'COMPLETED', 'Demo seeded job (image)', DATE_SUB(NOW(), INTERVAL 20 DAY), DATE_SUB(NOW(), INTERVAL 20 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0004';

INSERT INTO ai_match_candidates (job_id, case_id, similarity, is_above_threshold, review_status, created_at)
SELECT j.id, j.case_id, 0.8730, 1, 'VERIFIED', j.completed_at FROM ai_jobs j WHERE j.id = 'demo-job-0002';
INSERT INTO ai_match_candidates (job_id, case_id, similarity, is_above_threshold, review_status, created_at)
SELECT j.id, j.case_id, 0.8215, 1, 'VERIFIED', j.completed_at FROM ai_jobs j WHERE j.id = 'demo-job-0003';
INSERT INTO ai_match_candidates (job_id, case_id, similarity, is_above_threshold, review_status, created_at)
SELECT j.id, j.case_id, 0.7992, 1, 'VERIFIED', j.completed_at FROM ai_jobs j WHERE j.id = 'demo-job-0004';

-- Link each candidate to its case's verified sighting ------------------------------
UPDATE ai_match_candidates m
JOIN ai_jobs j ON j.id = m.job_id
JOIN sightings s ON s.case_id = j.case_id AND s.status = 'VERIFIED'
SET m.sighting_id = s.id
WHERE m.job_id IN ('demo-job-0002','demo-job-0003','demo-job-0004');

INSERT INTO review_decisions (candidate_id, reviewer_id, decision, reason, decided_at)
SELECT m.id, (SELECT id FROM users WHERE username='officer1'), 'VERIFIED',
       'Human review confirmed the AI match (fictional demo)', m.created_at
FROM ai_match_candidates m
WHERE m.job_id IN ('demo-job-0002','demo-job-0003','demo-job-0004');

-- family1 is also linked to the found case FT-DEMO-0003 (authorized) so the
-- VERIFIED_FOUND notification + wall demo are visible from the family portal
INSERT INTO family_case_links (case_id, user_id, relationship, is_authorized_for_notifications)
SELECT c.id, u.id, 'COUSIN', 1
FROM missing_person_cases c, users u
WHERE c.case_code = 'FT-DEMO-0003' AND u.username = 'family1';

-- Telegram channel demo: announcements already published ---------------------------
INSERT INTO telegram_publications (case_id, announcement_type, caption, status, telegram_message_id, attempts, sent_at, created_at)
SELECT c.id, 'MISSING_ALERT',
       'MISSING PERSON ALERT\n\nName: Arjun Kulkarni\nCase ID: FT-DEMO-0001\nLast Seen: Rampur City Park main gate\nDate: 2025-11-02\n\nIf you have relevant information, please submit a sighting through the official portal:\nhttp://localhost/public/case.php?id=1',
       'SENT', 'demo-channel-msg-101', 1, DATE_SUB(NOW(), INTERVAL 35 DAY), DATE_SUB(NOW(), INTERVAL 35 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0001';

INSERT INTO telegram_publications (case_id, announcement_type, caption, status, telegram_message_id, attempts, sent_at, created_at)
SELECT c.id, 'FOUND_ALERT',
       'PERSON FOUND - UPDATE\n\nName: Mohammed Faizan\nCase ID: FT-DEMO-0003\n\nThe investigation team has confirmed this case as VERIFIED FOUND after human verification.\n\nPublished with family consent.',
       'SENT', 'demo-channel-msg-102', 1, DATE_SUB(NOW(), INTERVAL 33 DAY), DATE_SUB(NOW(), INTERVAL 33 DAY)
FROM missing_person_cases c WHERE c.case_code = 'FT-DEMO-0003';

-- Private family notifications demo (in-app copy) ----------------------------------
INSERT INTO notifications (user_id, telegram_account_id, channel, event_type, subject, payload_json, status, created_at)
SELECT f.user_id, NULL, 'IN_APP', 'VERIFIED_FOUND', 'Case status updated to VERIFIED FOUND',
       JSON_OBJECT('case_code', c.case_code, 'person_name', c.person_full_name),
       'SENT', DATE_SUB(NOW(), INTERVAL 33 DAY)
FROM missing_person_cases c
JOIN family_case_links f ON f.case_id = c.id
JOIN users u ON u.id = f.user_id AND u.username = 'family1'
WHERE c.case_code = 'FT-DEMO-0003';
