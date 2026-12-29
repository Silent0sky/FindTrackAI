<?php
/**
 * FindTrack AI - shared helpers: layout, uploads, private storage, badges,
 * notifications, case codes. Everything the pages call.
 */
declare(strict_types=1);

// ---------------------------------------------------------------------------
// URLs / redirects / flash
// ---------------------------------------------------------------------------
function app_base_url(): string
{
    $scriptDir = str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'] ?? '/'));
    // SCRIPT_NAME is e.g. /admin/cases.php -> base is /
    return rtrim(preg_replace('#/(admin|family|investigation|camera|sightings|reports|api|dashboard|public)/.*$#', '', $scriptDir) ?? '', '/');
}

function redirect(string $to): void
{
    header('Location: ' . $to);
    exit;
}

function url(string $path = ''): string
{
    return app_base_url() . '/' . ltrim($path, '/');
}

function flash(string $type, string $message): void
{
    $_SESSION['flash'][] = ['type' => $type, 'message' => $message];
}

function take_flashes(): array
{
    $f = $_SESSION['flash'] ?? [];
    unset($_SESSION['flash']);
    return $f;
}

function e(?string $value): string
{
    return htmlspecialchars((string)$value, ENT_QUOTES, 'UTF-8');
}

// ---------------------------------------------------------------------------
// Shared HTML layout (Bootstrap 5, vendored locally - works offline)
// ---------------------------------------------------------------------------
/** Bootstrap Icons glyph for a navigation entry. */
function nav_icon(string $key): string
{
    $icons = [
        'home' => 'house-door-fill', 'public-directory' => 'people-fill', 'public-report' => 'camera-fill',
        'public-found' => 'heart-fill', 'admin' => 'speedometer2', 'investigation' => 'search',
        'family' => 'folder2-open', 'admin-cases' => 'briefcase-fill', 'admin-users' => 'people-fill',
        'admin-cameras' => 'camera-video-fill', 'admin-telegram' => 'telegram', 'admin-health' => 'heart-pulse-fill',
        'camera' => 'camera-fill', 'admin-review' => 'cpu-fill', 'sightings' => 'geo-alt-fill',
        'reports' => 'bar-chart-fill',
    ];
    return isset($icons[$key]) ? '<i class="bi bi-' . $icons[$key] . ' me-1" aria-hidden="true"></i>' : '';
}

function page_header(string $title, string $active = '', bool $public = false): void
{
    $base = app_base_url();
    $user = $_SESSION['full_name'] ?? '';
    $roles = current_roles();
    $csrfMeta = '<meta name="csrf-token" content="' . e(csrf_token()) . '">';
    $nav = '';
    if ($public) {
        // Public (no-login) navigation bar
        $pubLinks = [
            [url('index.php'), 'Home', 'home'],
            [url('public/missing-persons.php'), 'Missing Persons', 'public-directory'],
            [url('public/report-sighting.php'), 'Report a Sighting', 'public-report'],
            [url('public/found.php'), 'Found &amp; Reunited', 'public-found'],
        ];
        $navItems = '';
        foreach ($pubLinks as [$href, $label, $key]) {
            $cls = $key === $active ? 'nav-link active fw-semibold' : 'nav-link';
            $navItems .= '<li class="nav-item"><a class="' . $cls . '" href="' . $href . '">' . nav_icon($key) . $label . '</a></li>';
        }
        $signIn = is_logged_in()
            ? '<li class="nav-item"><a class="btn btn-outline-light btn-sm" href="' . e(url('dashboard/index.php')) . '"><i class="bi bi-grid-fill me-1"></i>My portal</a></li>'
            : '<li class="nav-item"><a class="btn btn-outline-light btn-sm" href="' . e(url('login.php')) . '"><i class="bi bi-box-arrow-in-right me-1"></i>Sign in</a></li>';
        $nav = '<nav class="navbar navbar-expand-lg navbar-dark bg-dark shadow-sm"><div class="container-fluid px-4">'
            . '<a class="navbar-brand fw-bold" href="' . e(url('index.php')) . '"><img src="' . e(url('assets/img/favicon.svg')) . '" alt="" width="28" height="28" class="me-2 align-text-bottom">FindTrack&nbsp;AI</a>'
            . '<button class="navbar-toggler" data-bs-toggle="collapse" data-bs-target="#pubnav"><span class="navbar-toggler-icon"></span></button>'
            . '<div class="collapse navbar-collapse" id="pubnav"><ul class="navbar-nav me-auto">' . $navItems . '</ul>'
            . '<ul class="navbar-nav">' . $signIn . '</ul></div></div></nav>';
    } elseif (is_logged_in()) {
        $link = function ($href, $label, $key) use ($active) {
            $cls = $key === $active ? 'nav-link active fw-semibold' : 'nav-link';
            return '<li class="nav-item"><a class="' . $cls . '" href="' . e($href) . '">' . nav_icon($key) . e($label) . '</a></li>';
        };
        $isAdmin = in_array(ROLE_ADMIN, $roles, true);
        $isOfficer = in_array(ROLE_INVESTIGATION, $roles, true);
        $isFamily = in_array(ROLE_FAMILY, $roles, true);
        $nav = '<nav class="navbar navbar-expand-lg navbar-dark bg-dark shadow-sm"><div class="container-fluid px-4">'
            . '<a class="navbar-brand fw-bold" href="' . e(url('dashboard/index.php')) . '"><img src="' . e(url('assets/img/favicon.svg')) . '" alt="" width="28" height="28" class="me-2 align-text-bottom">FindTrack&nbsp;AI</a>'
            . '<button class="navbar-toggler" data-bs-toggle="collapse" data-bs-target="#mainnav"><span class="navbar-toggler-icon"></span></button>'
            . '<div class="collapse navbar-collapse" id="mainnav"><ul class="navbar-nav me-auto">'
            . ($isAdmin ? $link(url('admin/index.php'), 'Admin', 'admin') : '')
            . ($isAdmin || $isOfficer ? $link(url('investigation/index.php'), 'Investigation', 'investigation') : '')
            . ($isFamily && !$isAdmin ? $link(url('family/index.php'), 'My Cases', 'family') : '')
            . ($isAdmin ? $link(url('admin/cases.php'), 'Cases', 'admin-cases') . $link(url('admin/users.php'), 'Users', 'admin-users') . $link(url('admin/cameras.php'), 'Cameras', 'admin-cameras') . $link(url('admin/telegram.php'), 'Telegram', 'admin-telegram') . $link(url('admin/health.php'), 'Health', 'admin-health') : '')
            . ($isAdmin || $isOfficer ? $link(url('camera/index.php'), 'Camera', 'camera') : '')
            . ($isAdmin ? $link(url('admin/review.php'), 'AI Review', 'admin-review') : '')
            . ($isAdmin || $isOfficer ? $link(url('sightings/index.php'), 'Sightings', 'sightings') : '')
            . ($isAdmin ? $link(url('reports/index.php'), 'Reports', 'reports') : '')
            . '</ul><ul class="navbar-nav">'
            . '<li class="nav-item"><span class="navbar-text me-3"><i class="bi bi-person-circle me-1"></i>' . e($user) . '</span></li>'
            . '<li class="nav-item"><a class="btn btn-outline-light btn-sm" href="' . e(url('logout.php')) . '"><i class="bi bi-box-arrow-right me-1"></i>Logout</a></li>'
            . '</ul></div></div></nav>';
    }
    echo '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        . '<meta name="viewport" content="width=device-width, initial-scale=1">' . $csrfMeta
        . '<title>' . e($title) . ' - FindTrack AI</title>'
        . '<link rel="stylesheet" href="' . e(url('assets/vendor/bootstrap.min.css')) . '">'
        . '<link rel="stylesheet" href="' . e(url('assets/vendor/leaflet.css')) . '">'
        . '<link rel="stylesheet" href="' . e(url('assets/vendor/bootstrap-icons.min.css')) . '">'
        . '<link rel="icon" type="image/svg+xml" href="' . e(url('assets/img/favicon.svg')) . '">'
        . '<link rel="stylesheet" href="' . e(url('assets/css/style.css')) . '">'
        . '</head><body class="bg-body-tertiary">' . $nav
        . '<main class="container-fluid px-4 py-4" style="max-width:1400px">';
    foreach (take_flashes() as $f) {
        echo '<div class="alert alert-' . e($f['type']) . ' alert-dismissible fade show" role="alert">'
            . '<i class="bi ' . (['success' => 'bi-check-circle-fill', 'danger' => 'bi-x-circle-fill', 'warning' => 'bi-exclamation-triangle-fill'][$f['type']] ?? 'bi-info-circle-fill') . ' me-2"></i>'
            . e($f['message']) . '<button type="button" class="btn-close" data-bs-dismiss="alert"></button></div>';
    }
}

function page_footer(): void
{
    echo '</main><footer class="text-center text-secondary small py-4">'
        . '<i class="bi bi-shield-check me-1"></i>FindTrack AI - local prototype for authorized missing-person assistance. '
        . 'All candidate matches require human verification.</footer>'
        . '<script src="' . e(url('assets/vendor/bootstrap.bundle.min.js')) . '"></script>'
        . '<script src="' . e(url('assets/vendor/leaflet.js')) . '"></script>'
        . '<script src="' . e(url('assets/js/main.js')) . '"></script>'
        . '</body></html>';
}

// ---------------------------------------------------------------------------
// Case status model (V2)
// ---------------------------------------------------------------------------
const CASE_STATUSES = [
    'DRAFT', 'PENDING_APPROVAL', 'ACTIVE_MISSING', 'SIGHTING_RECEIVED',
    'UNDER_REVIEW', 'PENDING_VERIFICATION', 'VERIFIED_FOUND', 'CLOSED',
];
/** Statuses in which the person is still being searched for. */
const ACTIVE_SEARCH_STATUSES = ['PENDING_APPROVAL', 'ACTIVE_MISSING', 'SIGHTING_RECEIVED', 'UNDER_REVIEW', 'PENDING_VERIFICATION'];
/** The only status in which a human has confirmed a person is found. */
const FOUND_STATUS = 'VERIFIED_FOUND';
/** Statuses eligible for the public "Found & Reunited" wall (with resolved_at). */
const WALL_ELIGIBLE_STATUSES = ['VERIFIED_FOUND', 'CLOSED'];

function status_badge(string $status): string
{
    $map = [
        'DRAFT'                  => 'secondary',
        'PENDING_APPROVAL'       => 'warning text-dark',
        'ACTIVE_MISSING'         => 'primary',
        'SIGHTING_RECEIVED'      => 'info text-dark',
        'UNDER_REVIEW'           => 'info text-dark',
        'PENDING_VERIFICATION'   => 'warning text-dark',
        'VERIFIED_FOUND'         => 'success',
        'CLOSED'                 => 'dark',
        'PENDING_REVIEW'         => 'warning text-dark',
        'VERIFIED'               => 'success',
        'REJECTED'               => 'danger',
        'QUEUED'                 => 'secondary',
        'PROCESSING'             => 'info text-dark',
        'COMPLETED'              => 'success',
        'FAILED'                 => 'danger',
        'PENDING'                => 'warning text-dark',
        'SENT'                   => 'success',
        'SKIPPED'                => 'secondary',
        'ACTIVE'                 => 'success',
        'ABORTED'                => 'danger',
        'ONLINE'                 => 'success',
        'OFFLINE'                => 'danger',
    ];
    $cls = $map[$status] ?? 'secondary';
    $label = ucwords(strtolower(str_replace('_', ' ', $status)));
    if ($status === 'PENDING_REVIEW' || $status === 'PENDING_VERIFICATION') {
        $label = 'Pending human verification';
    }
    return '<span class="badge ' . $cls . '">' . e($label) . '</span>';
}

// ---------------------------------------------------------------------------
// Telegram: settings + public channel publication queue
// ---------------------------------------------------------------------------
/** Read a Telegram setting: DB (admin UI) first, .env fallback. */
function tg_setting(string $key, string $default = ''): string
{
    try {
        $stmt = db()->prepare('SELECT setting_value FROM telegram_settings WHERE setting_key = ? LIMIT 1');
        $stmt->execute([$key]);
        $v = $stmt->fetchColumn();
        if ($v !== false && $v !== '') {
            return (string)$v;
        }
    } catch (Throwable) {
        // table may not exist yet on a not-yet-migrated DB - fall through to env
    }
    return env($key, $default);
}

function tg_save_setting(string $key, string $value, int $userId): void
{
    db()->prepare(
        'INSERT INTO telegram_settings (setting_key, setting_value, updated_by) VALUES (?, ?, ?)
         ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value), updated_by = VALUES(updated_by)'
    )->execute([$key, $value, $userId]);
}

function tg_token(): string
{
    return tg_setting('TELEGRAM_BOT_TOKEN', env('TELEGRAM_BOT_TOKEN', ''));
}

function tg_channel_id(): string
{
    return tg_setting('TELEGRAM_CHANNEL_ID', env('TELEGRAM_CHANNEL_ID', ''));
}

function tg_channel_enabled(): bool
{
    return tg_setting('TELEGRAM_PUBLIC_ENABLED', '1') === '1';
}

function tg_configured(): bool
{
    $token = tg_token();
    return $token !== '' && str_contains($token, ':');
}

/**
 * Queue a public channel announcement. The UNIQUE (case_id, announcement_type)
 * key makes duplicate announcements impossible: re-publishing the same alert
 * type simply resets the existing row to PENDING (visible once in the log).
 */
function queue_publication(int $caseId, string $type, string $caption, ?int $mediaFileId = null): void
{
    // case_id 0 = channel test message (stored as NULL -> no FK violation,
    // the unique key allows unlimited test rows while real alerts are deduped)
    $caseId = $caseId > 0 ? $caseId : null;
    db()->prepare(
        'INSERT INTO telegram_publications (case_id, announcement_type, caption, media_file_id, status)
         VALUES (?, ?, ?, ?, "PENDING")
         ON DUPLICATE KEY UPDATE caption = VALUES(caption), media_file_id = VALUES(media_file_id),
            status = "PENDING", attempts = 0, last_error = NULL, sent_at = NULL'
    )->execute([$caseId, $type, $caption, $mediaFileId]);
}

/** Build the public MISSING PERSON ALERT caption (approved fields only). */
function build_missing_alert_caption(array $case): string
{
    $lines = [
        'MISSING PERSON ALERT',
        '',
        'Name: ' . $case['person_full_name'],
        'Case ID: ' . $case['case_code'],
    ];
    $fields = explode(',', (string)($case['public_fields'] ?? ''));
    if (in_array('AGE', $fields, true) && $case['person_age'] !== null) {
        $lines[] = 'Age: ' . (int)$case['person_age'];
    }
    $lines[] = 'Last Seen: ' . ($case['last_seen_location'] ?: 'not provided');
    $lines[] = 'Date: ' . ($case['last_seen_datetime'] ? date('Y-m-d', strtotime((string)$case['last_seen_datetime'])) : 'not provided');
    if (!empty($case['public_description'])) {
        $lines[] = '';
        $lines[] = 'Description: ' . mb_substr((string)$case['public_description'], 0, 400);
    }
    $lines[] = '';
    $lines[] = 'If you have relevant information, please submit a sighting through the official portal:';
    $lines[] = rtrim(env('APP_URL', 'http://localhost'), '/') . '/public/case.php?id=' . (int)$case['id'];
    return implode("\n", $lines);
}

/** Build the public PERSON FOUND caption (approved fields only). */
function build_found_alert_caption(array $case): string
{
    $lines = [
        'PERSON FOUND - UPDATE',
        '',
        'Name: ' . $case['person_full_name'],
        'Case ID: ' . $case['case_code'],
        '',
        'The investigation team has confirmed this case as VERIFIED FOUND after human verification.',
    ];
    if (!empty($case['resolved_at'])) {
        $lines[] = 'Confirmed on: ' . date('Y-m-d', strtotime((string)$case['resolved_at']));
    }
    $lines[] = '';
    $lines[] = 'Published with family consent. Thank you to everyone who submitted information.';
    return implode("\n", $lines);
}

// ---------------------------------------------------------------------------
// Sighting reference codes (public submission receipts)
// ---------------------------------------------------------------------------
function next_sighting_reference(PDO $pdo): string
{
    $year = date('Y');
    $stmt = $pdo->prepare("SELECT COUNT(*) AS c FROM sightings WHERE reference_code LIKE ?");
    $stmt->execute(["SIGHT-{$year}-%"]);
    $n = (int)$stmt->fetch()['c'] + 1;
    return sprintf('SIGHT-%s-%06d', $year, $n);
}

// ---------------------------------------------------------------------------
// Uploads -> private storage (files NEVER live inside the web root or DB)
// ---------------------------------------------------------------------------
const ALLOWED_IMAGE_MIME = ['image/jpeg', 'image/png', 'image/webp'];
const ALLOWED_VIDEO_MIME = ['video/mp4', 'video/webm', 'video/quicktime'];

/** Validate + store an uploaded media file. $userId may be NULL for anonymous public reporters. Returns array|false. */
function store_private_upload(string $field, string $kind, int $caseId, ?int $userId, string $originalName): array|false
{
    if (!isset($_FILES[$field]) || $_FILES[$field]['error'] !== UPLOAD_ERR_OK) {
        flash('danger', 'Upload failed (error code ' . ($_FILES[$field]['error'] ?? 'none') . ').');
        return false;
    }
    $tmp = $_FILES[$field]['tmp_name'];
    $size = (int)$_FILES[$field]['size'];
    $maxMb = $kind === 'video' ? env_int('MAX_VIDEO_MB', 200) : env_int('MAX_IMAGE_MB', 15);
    if ($size <= 0 || $size > $maxMb * 1024 * 1024) {
        flash('danger', "File size must be between 1 byte and {$maxMb} MB.");
        return false;
    }
    $finfo = new finfo(FILEINFO_MIME_TYPE);
    $mime = $finfo->file($tmp) ?: 'application/octet-stream';
    if ($kind === 'image' && !in_array($mime, ALLOWED_IMAGE_MIME, true)) {
        flash('danger', 'Only JPG, PNG or WebP images are allowed.');
        return false;
    }
    if ($kind === 'video' && !in_array($mime, ALLOWED_VIDEO_MIME, true)) {
        flash('danger', 'Only MP4, WebM or MOV videos are allowed.');
        return false;
    }

    $extMap = ['image/jpeg' => '.jpg', 'image/png' => '.png', 'image/webp' => '.webp',
               'video/mp4' => '.mp4', 'video/webm' => '.webm', 'video/quicktime' => '.mov'];
    $uuid = uuid_v4();
    $ext = $extMap[$mime] ?? '.bin';
    $subdir = $kind === 'video' ? 'sightings' : ($kind === 'reference' ? 'cases' : 'sightings');
    $kindDb = match ($kind) {
        'reference' => 'CASE_REFERENCE',
        'video' => 'SIGHTING_VIDEO',
        default => 'SIGHTING_PHOTO',
    };
    $dir = PRIVATE_PATH . DIRECTORY_SEPARATOR . $subdir . DIRECTORY_SEPARATOR . $caseId;
    if (!is_dir($dir) && !mkdir($dir, 0770, true)) {
        flash('danger', 'Storage directory could not be created.');
        return false;
    }
    $relPath = "private/{$subdir}/{$caseId}/{$uuid}{$ext}";
    $dest = PRIVATE_PATH . DIRECTORY_SEPARATOR . $subdir . DIRECTORY_SEPARATOR . $caseId . DIRECTORY_SEPARATOR . $uuid . $ext;
    if (!move_uploaded_file($tmp, $dest)) {
        flash('danger', 'Could not move the uploaded file into private storage.');
        return false;
    }
    @chmod($dest, 0660);

    $stmt = db()->prepare(
        'INSERT INTO media_files (file_uuid, kind, case_id, storage_path, original_filename, mime_type, file_size_bytes, sha256, uploaded_by)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)'
    );
    $stmt->execute([
        $uuid, $kindDb, $caseId, $relPath, $originalName, $mime, $size,
        hash_file('sha256', $dest) ?: null, $userId,
    ]);
    $mediaId = (int)db()->lastInsertId();
    return ['id' => $mediaId, 'uuid' => $uuid, 'rel_path' => $relPath, 'abs_path' => $dest,
            'mime' => $mime, 'kind_db' => $kindDb, 'is_video' => $kind === 'video'];
}

/** Store a file already on disk (e.g. AI crop) as media_files row. */
function register_private_file(string $absPath, string $relPath, string $kindDb, int $caseId, string $mime): ?int
{
    try {
        $stmt = db()->prepare(
            'INSERT INTO media_files (file_uuid, kind, case_id, storage_path, original_filename, mime_type, file_size_bytes, sha256)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?)'
        );
        $uuid = uuid_v4();
        $stmt->execute([$uuid, $kindDb, $caseId, $relPath, basename($absPath), $mime,
                        (int)(@filesize($absPath) ?: 0), @hash_file('sha256', $absPath) ?: null]);
        return (int)db()->lastInsertId();
    } catch (Throwable $e) {
        error_log('[FindTrack] register_private_file failed: ' . $e->getMessage());
        return null;
    }
}

function uuid_v4(): string
{
    $data = random_bytes(16);
    $data[6] = chr((ord($data[6]) & 0x0f) | 0x40);
    $data[8] = chr((ord($data[8]) & 0x3f) | 0x80);
    return vsprintf('%s%s-%s-%s-%s-%s%s%s', str_split(bin2hex($data), 4));
}

// ---------------------------------------------------------------------------
// Case helpers
// ---------------------------------------------------------------------------
function next_case_code(PDO $pdo): string
{
    $year = date('Y');
    $stmt = $pdo->prepare("SELECT COUNT(*) AS c FROM missing_person_cases WHERE case_code LIKE ?");
    $stmt->execute(["FT-{$year}-%"]);
    $n = (int)$stmt->fetch()['c'] + 1;
    return sprintf('FT-%s-%04d', $year, $n);
}

function change_case_status(int $caseId, string $newStatus, ?int $changedBy, string $note = ''): void
{
    $pdo = db();
    db_ensure_public_columns(); // resolved_at / is_public_success must exist before we touch them
    $old = $pdo->prepare('SELECT status, person_full_name FROM missing_person_cases WHERE id = ?');
    $old->execute([$caseId]);
    $row = $old->fetch();
    if (!$row || $row['status'] === $newStatus) {
        return;
    }
    $pdo->prepare('UPDATE missing_person_cases SET status = ? WHERE id = ?')->execute([$newStatus, $caseId]);
    $pdo->prepare(
        'INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note) VALUES (?, ?, ?, ?, ?)'
    )->execute([$caseId, $row['status'], $newStatus, $changedBy, $note]);

    // Keep the public "Found & Reunited" wall in sync: entering VERIFIED_FOUND
    // stamps the resolution date and publishes the name (removable from the
    // case page); reverting a found status unpublishes. CLOSED keeps the wall
    // entry when it was reached from a found state (resolved_at stays set).
    $wasFound = $row['status'] === FOUND_STATUS;
    $isFound  = $newStatus === FOUND_STATUS;
    if ($isFound && !$wasFound) {
        $pdo->prepare(
            'UPDATE missing_person_cases SET resolved_at = COALESCE(resolved_at, NOW()), is_public_success = 1 WHERE id = ?'
        )->execute([$caseId]);
    } elseif ($wasFound && $newStatus !== 'CLOSED') {
        $pdo->prepare(
            'UPDATE missing_person_cases SET resolved_at = NULL, is_public_success = 0 WHERE id = ?'
        )->execute([$caseId]);
    }

    audit_log($changedBy, 'CASE_STATUS_CHANGED', 'case', (string)$caseId, ['from' => $row['status'], 'to' => $newStatus]);

    // Private family notifications: VERIFIED_FOUND gets its dedicated message,
    // all other transitions a short status update (in-app + Telegram queue).
    $eventType = $newStatus === FOUND_STATUS ? 'VERIFIED_FOUND' : 'CASE_STATUS_CHANGED';
    $fam = $pdo->prepare(
        'SELECT f.user_id, t.id AS tg_id, c.case_code, c.person_full_name
         FROM family_case_links f
         JOIN missing_person_cases c ON c.id = f.case_id
         LEFT JOIN telegram_accounts t ON t.user_id = f.user_id AND t.is_active = 1
         WHERE f.case_id = ? AND f.is_authorized_for_notifications = 1'
    );
    $fam->execute([$caseId]);
    foreach ($fam->fetchAll() as $f) {
        enqueue_notification(
            (int)$f['user_id'],
            $f['tg_id'] ? (int)$f['tg_id'] : null,
            $eventType,
            ($eventType === 'VERIFIED_FOUND' ? 'IMPORTANT CASE UPDATE - ' : 'Case status changed to ') . $newStatus,
            [
                'case_code' => $f['case_code'],
                'person_name' => $f['person_full_name'],
                'new_status' => $newStatus,
                'changed_at' => date('d M Y, H:i'),
                'note' => $note,
                'portal_url' => env('APP_URL', 'http://localhost') . '/family/index.php',
            ]
        );
    }
}

// ---------------------------------------------------------------------------
// Notifications (in-app + Telegram queue)
// ---------------------------------------------------------------------------
function enqueue_notification(?int $userId, ?int $telegramAccountId, string $eventType, string $subject, array $payload): void
{
    $stmt = db()->prepare(
        'INSERT INTO notifications (user_id, telegram_account_id, channel, event_type, subject, payload_json, status)
         VALUES (?, ?, ?, ?, ?, ?, ?)'
    );
    $channel = $eventType === 'ACCOUNT_LINKED' ? 'IN_APP' : 'TELEGRAM';
    if ($eventType === 'ACCOUNT_LINKED') {
        $stmt->execute([$userId, null, 'IN_APP', $eventType, $subject, json_encode($payload, JSON_UNESCAPED_UNICODE), 'PENDING']);
    } else {
        $stmt->execute([$userId, $telegramAccountId, $channel, $eventType, $subject, json_encode($payload, JSON_UNESCAPED_UNICODE), 'PENDING']);
        if ($userId) { // keep an in-app copy for the dashboard feed
            $stmt2 = db()->prepare(
                'INSERT INTO notifications (user_id, telegram_account_id, channel, event_type, subject, payload_json, status)
                 VALUES (?, NULL, \'IN_APP\', ?, ?, ?, ?)'
            );
            $stmt2->execute([$userId, $eventType, $subject, json_encode($payload, JSON_UNESCAPED_UNICODE), 'SENT']);
        }
    }
}

function format_similarity($similarity): string
{
    return number_format((float)$similarity * 100, 1) . '%';
}

// ---------------------------------------------------------------------------
// Public homepage stats: found / recognised counters + success wall
// ---------------------------------------------------------------------------
/**
 * Aggregated, privacy-safe statistics for the public landing page.
 *
 * - counters are pure aggregate numbers (no personal details);
 * - the "wall" lists only cases an authorized officer published
 *   (is_public_success = 1 AND status MATCH_VERIFIED / CLOSED_FOUND) and
 *   exposes just the name, case code, status, last-seen area and date;
 * - degrades to zeros when the database is not ready, so the public page
 *   never fatal-errors because of the database.
 */
function public_success_stats(): array
{
    $stats = ['ready' => false, 'total_cases' => 0, 'active_cases' => 0,
              'found_cases' => 0, 'verified_matches' => 0, 'verified_sightings' => 0,
              'wall' => [], 'recent' => []];
    if (!db_schema_ready()) {
        return $stats;
    }
    db_ensure_public_columns();
    try {
        $pdo = db();
        $stats['ready'] = true;
        $stats['total_cases'] = (int)$pdo->query('SELECT COUNT(*) FROM missing_person_cases')->fetchColumn();
        $stats['active_cases'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM missing_person_cases
             WHERE status IN ('PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED','UNDER_REVIEW','PENDING_VERIFICATION')"
        )->fetchColumn();
        $stats['found_cases'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM missing_person_cases
             WHERE status = 'VERIFIED_FOUND' OR (status = 'CLOSED' AND resolved_at IS NOT NULL)"
        )->fetchColumn();
        $stats['verified_matches'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM ai_match_candidates WHERE review_status = 'VERIFIED'"
        )->fetchColumn();
        $stats['verified_sightings'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM sightings WHERE status = 'VERIFIED'"
        )->fetchColumn();

        $stats['wall'] = $pdo->query(
            "SELECT case_code, person_full_name, person_age, person_gender, status,
                    last_seen_location, resolved_at, updated_at
             FROM missing_person_cases
             WHERE is_public_success = 1 AND resolved_at IS NOT NULL
               AND status IN ('VERIFIED_FOUND','CLOSED')
             ORDER BY COALESCE(resolved_at, updated_at) DESC
             LIMIT 12"
        )->fetchAll();

        $stats['recent'] = $pdo->query(
            "SELECT c.person_full_name, c.case_code, m.similarity, rd.decided_at,
                    rv.full_name AS reviewer
             FROM ai_match_candidates m
             JOIN missing_person_cases c ON c.id = m.case_id
             JOIN review_decisions rd ON rd.candidate_id = m.id
             LEFT JOIN users rv ON rv.id = rd.reviewer_id
             WHERE m.review_status = 'VERIFIED'
             ORDER BY rd.decided_at DESC
             LIMIT 8"
        )->fetchAll();
        return $stats;
    } catch (Throwable $e) {
        error_log('[FindTrack] public_success_stats failed: ' . $e->getMessage());
        return ['ready' => false, 'total_cases' => 0, 'active_cases' => 0,
                'found_cases' => 0, 'verified_matches' => 0, 'verified_sightings' => 0,
                'wall' => [], 'recent' => []];
    }
}

// ---------------------------------------------------------------------------
// Public missing-person directory (privacy-safe helpers)
// ---------------------------------------------------------------------------
/** First PUBLIC-approved reference photo id of a case (0 = none). */
function public_case_photo_id(int $caseId): int
{
    try {
        $stmt = db()->prepare(
            "SELECT id FROM media_files
             WHERE case_id = ? AND kind = 'CASE_REFERENCE' AND is_public = 1
             ORDER BY created_at DESC LIMIT 1"
        );
        $stmt->execute([$caseId]);
        return (int)($stmt->fetchColumn() ?: 0);
    } catch (Throwable) {
        return 0;
    }
}

/** Directory counters for the public pages (aggregate numbers only). */
function public_directory_stats(): array
{
    $out = ['ready' => false, 'public_total' => 0, 'public_active' => 0, 'found_published' => 0];
    if (!db_schema_ready()) {
        return $out;
    }
    db_ensure_public_columns();
    try {
        $pdo = db();
        $out['ready'] = true;
        $out['public_total'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM missing_person_cases WHERE is_public = 1"
        )->fetchColumn();
        $out['public_active'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM missing_person_cases
             WHERE is_public = 1 AND status IN ('PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED','UNDER_REVIEW','PENDING_VERIFICATION')"
        )->fetchColumn();
        $out['found_published'] = (int)$pdo->query(
            "SELECT COUNT(*) FROM missing_person_cases
             WHERE is_public_success = 1 AND resolved_at IS NOT NULL AND status IN ('VERIFIED_FOUND','CLOSED')"
        )->fetchColumn();
    } catch (Throwable) {
        $out['ready'] = false;
    }
    return $out;
}

function user_case_list(array $roles, ?int $userId): array
{
    $pdo = db();
    if (in_array(ROLE_ADMIN, $roles, true)) {
        return $pdo->query('SELECT * FROM missing_person_cases ORDER BY updated_at DESC LIMIT 100')->fetchAll();
    }
    if (in_array(ROLE_INVESTIGATION, $roles, true)) {
        $s = $pdo->prepare('SELECT * FROM missing_person_cases WHERE assigned_officer = ? ORDER BY updated_at DESC LIMIT 100');
        $s->execute([$userId]);
        return $s->fetchAll();
    }
    $s = $pdo->prepare(
        'SELECT c.* FROM missing_person_cases c JOIN family_case_links f ON f.case_id = c.id
         WHERE f.user_id = ? ORDER BY c.updated_at DESC LIMIT 100'
    );
    $s->execute([$userId]);
    return $s->fetchAll();
}
