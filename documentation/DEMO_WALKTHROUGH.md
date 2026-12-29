# FindTrack AI - Demonstration Workflow (college demo script)

Run once before the demo: `scripts\install.bat`, `scripts\start.bat`,
`scripts\health_check.bat` (all green), `python scripts\detect_system.py`
(hardware report on screen). Import `database\seed_demo.sql` for the fictional
demo data (5 cases incl. found/reunited wall + public directory), or register
cases live - step 2.

**Media rule:** use your own photo (e.g. a selfie) or a licensed free stock
image of a person. Never real missing-person data. Take two photos: one as the
"reference", one similar-but-different as the "sighting".

## Part A - Core portal workflow

| # | Step | Where |
|---|------|-------|
| 1 | Admin login (`admin / Admin@12345`) | /login.php |
| 2 | Register the fictional missing-person case (name, age, description, last-seen). Optionally tick "Publish to the public directory immediately" | Admin > Cases > Register new case |
| 3 | Upload the reference photo - stored privately and indexed (shows method + device on success). Tick "Public photo" on the photo when the case is public | case page > Reference photos |
| 4 | Verify the AI index: "Quick AI compare" with a test image shows live similarity | case page |
| 5 | Start an authorized camera session (consent checkbox + browser permission prompt) and capture a photo, or use Sightings > Submit sighting with a file | Camera console / Sightings |
| 6 | Watch processing: the sighting detail page polls `job-status` and ingests candidates automatically. The case status moves ACTIVE_MISSING -> SIGHTING_RECEIVED -> PENDING_VERIFICATION | Sightings > open sighting |
| 7 | Candidate results appear with similarity %, crop vs reference side-by-side - all marked PENDING HUMAN VERIFICATION. Approve/reject the sighting itself on the same page | sighting page |
| 8 | Investigation officer (`officer1 / Officer@12345`) verifies the candidate: fills recovery details, optionally ticks "publish FOUND_ALERT", clicks Verify | Investigation > assigned case > Review |
| 9 | Family member `family1` receives TWO Telegram messages if linked (`/link CODE` or `/start CODE` beforehand): (a) NEW CANDIDATE SIGHTING after AI processing, (b) VERIFIED FOUND after the officer decision. In-app copies appear on the family dashboard | phone + Family dashboard |
| 10 | Admin sees status VERIFIED_FOUND, the full timeline, and the channel announcement in the log | Admin dashboard / case page / Telegram page |
| 11 | Open the public homepage WITHOUT logging in: counters + "Reunited wall" now include this person (name, case code, verified date) | http://localhost (public) |

Publishing control: on each case page (Admin > Cases > open case > Actions) the
officer controls the "Found & Reunited" wall switch and the public-directory
switch (with age/gender fields + public description). Both take effect
immediately on the public pages.

## Part B - Public portal (no login)

| # | Step | Where |
|---|------|-------|
| 12 | Open the public missing-persons directory - only approved cases appear, with approved fields only | /public/missing-persons.php |
| 13 | Search by name, city and case ID; filter by status (missing / found / closed) | directory search bar |
| 14 | Open a public case: approved photo, description, last-seen area map, VERIFIED sighting timeline | /public/case.php?id=N |
| 15 | Submit a sighting WITHOUT an account: select case, upload photo, city + date/time, description, answer the CAPTCHA, optional contact | /public/report-sighting.php |
| 16 | Show the submission reference number (SIGHT-YYYY-NNNNNN) - the sighting is PENDING_REVIEW and the AI job queued | confirmation screen |
| 17 | Log in as admin/officer and review the public submission (reporter contact visible to reviewers only) | Sightings > open the new sighting |
| 18 | Telegram channel: publish MISSING_ALERT from the case page; show the message arriving in the channel; click again to prove duplicate prevention (only one message per type) | case page > Telegram public channel |
| 19 | Mark a case VERIFIED FOUND (verify a candidate) with "publish FOUND_ALERT" ticked - the recovery message arrives in the channel | Investigation > Review |
| 20 | Open /public/found.php - the wall counts and names update | /public/found.php |
| 21 | Mobile check: open the same public pages on a phone (Bootstrap grid is responsive; via Cloudflare tunnel or LAN IP) | phone browser |

Fallback demo without any person photo: `python scripts\generate_demo_media.py`
and upload the placeholders - the pipeline completes honestly with
"0 persons detected", demonstrating that no fabricated results are produced.

Talking points for the examiners:

1. Hardware-first install: `detect_system.py` output -> PyTorch wheel choice
   (GPU/CPU) with runtime CUDA verification and automatic fallback.
2. Privacy: media never in the DB, private storage streaming with RBAC,
   family never sees unverified crops, consent + audit trails, public pages
   render only approved fields.
3. Engineering: queue-based processing with limits, single model load,
   GPU memory management, honest FAILED states, same-origin /ai/ proxy with
   server-side API key, Cloudflare tunnel exposing port 80 only.
4. AI ethics: similarity is a visual measure; every candidate is
   PENDING HUMAN VERIFICATION; only a human officer can set VERIFIED_FOUND.
5. Telegram: public channel announcements are deduplicated by a unique
   database key and retried up to 5 times; family messages stay private and
   require prior /start (Telegram policy); nothing private goes to the channel.
