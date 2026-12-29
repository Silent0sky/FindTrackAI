<?php
/**
 * FindTrack AI - AJAX: poll an AI job through the Python service and, when
 * COMPLETED, ingest results into the database (analysis + candidates + crops).
 * Idempotent: ingestion runs only once per job.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION, ROLE_FAMILY);

header('Content-Type: application/json');

$sightingId = (int)($_GET['sighting_id'] ?? 0);
$sightStmt = db()->prepare('SELECT case_id FROM sightings WHERE id = ? LIMIT 1');
$sightStmt->execute([$sightingId]);
$caseId = (int)($sightStmt->fetch()['case_id'] ?? 0);
if ($sightingId <= 0 || $caseId <= 0 || !can_access_case($caseId)) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'error' => 'No access']);
    exit;
}

$stmt = db()->prepare('SELECT * FROM ai_jobs WHERE sighting_id = ? ORDER BY created_at DESC LIMIT 1');
$stmt->execute([$sightingId]);
$job = $stmt->fetch();
if (!$job) {
    echo json_encode(['ok' => true, 'job' => null]);
    exit;
}

// Poll the Python service for the freshest status
$remote = ai_job_status($job['id']);
if ($remote['ok'] ?? false) {
    $status = strtoupper((string)($remote['status'] ?? $job['status']));
    $upd = db()->prepare(
        'UPDATE ai_jobs SET status = ?, progress_message = ?, error_message = ?, completed_at = ? WHERE id = ?'
    );
    $upd->execute([
        $status,
        (string)($remote['progress'] ?? ''),
        (string)($remote['error'] ?? ''),
        in_array($status, ['COMPLETED', 'FAILED'], true) ? date('Y-m-d H:i:s') : null,
        $job['id'],
    ]);
    $job['status'] = $status;
    $job['error_message'] = (string)($remote['error'] ?? '');
} else {
    // service unreachable: report stored status (honest, not fabricated)
    $remote = ['status' => $job['status'], 'progress' => $job['progress_message'], 'poll_error' => $remote['error'] ?? 'AI service unreachable'];
}

// Ingest once, when completed
if ($job['status'] === 'COMPLETED' && $job['result_json'] === null && ($remote['result'] ?? null)) {
    $result = $remote['result'];
    $pdo = db();
    try {
        $pdo->beginTransaction();
        $pdo->prepare('UPDATE ai_jobs SET result_json = ? WHERE id = ?')
            ->execute([json_encode($result, JSON_UNESCAPED_UNICODE), $job['id']]);

        $pdo->prepare(
            'INSERT INTO ai_analysis (job_id, case_id, sighting_id, frames_analyzed, persons_detected, feature_method, device_used, processing_ms)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?)'
        )->execute([
            $job['id'], $caseId, $sightingId,
            (int)($result['frames_analyzed'] ?? 0),
            (int)($result['persons_detected'] ?? 0),
            (string)($result['feature_method'] ?? ''),
            (string)($result['device_used'] ?? ''),
            (int)($result['processing_ms'] ?? 0),
        ]);

        $candCount = 0;
        foreach (($result['candidates'] ?? []) as $c) {
            $cropMediaId = null;
            $relPath = $c['crop_path'] ?? '';
            if ($relPath !== '' && !str_contains($relPath, '..')) {
                // AI saves crops under storage/private/ai_crops/<jobId>/ (settings.crops_dir),
                // reported as "ai_crops/<jobId>/<name>.jpg". The media_files row stores the
                // "private/" prefixed path so media.php resolves it inside private storage.
                $abs = PRIVATE_PATH . DIRECTORY_SEPARATOR
                    . str_replace('/', DIRECTORY_SEPARATOR, $relPath);
                if (is_file($abs)) {
                    $cropMediaId = register_private_file($abs, 'private/' . $relPath, 'CROP_CANDIDATE', $caseId, 'image/jpeg');
                }
            }
            $refId = null;
            $refStmt = $pdo->prepare('SELECT id FROM media_files WHERE file_uuid = ? LIMIT 1');
            $refStmt->execute([(string)($c['reference_id'] ?? '')]);
            if ($ref = $refStmt->fetch()) {
                $refId = (int)$ref['id'];
            }
            $pdo->prepare(
                'INSERT INTO ai_match_candidates
                 (job_id, case_id, sighting_id, reference_media_id, crop_media_id, similarity, is_above_threshold,
                  frame_ts_seconds, bbox_x1, bbox_y1, bbox_x2, bbox_y2, review_status)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "PENDING_REVIEW")'
            )->execute([
                $job['id'], $caseId, $sightingId, $refId, $cropMediaId,
                (float)($c['similarity'] ?? 0),
                !empty($c['above_threshold']) ? 1 : 0,
                (float)($c['frame_ts'] ?? 0),
                (int)($c['bbox'][0] ?? 0), (int)($c['bbox'][1] ?? 0),
                (int)($c['bbox'][2] ?? 0), (int)($c['bbox'][3] ?? 0),
            ]);
            $candCount++;
        }

        if ($candCount > 0) {
            $pdo->prepare("UPDATE sightings SET status = 'UNDER_REVIEW' WHERE id = ? AND status = 'PENDING_REVIEW'")
                ->execute([$sightingId]);

            // The case moves into PENDING_VERIFICATION while a human reviews
            // the AI candidates (never auto-closes; never marks anyone found).
            $cur = $pdo->prepare('SELECT status FROM missing_person_cases WHERE id = ?');
            $cur->execute([$caseId]);
            $caseStatus = (string)($cur->fetchColumn() ?: '');
            if (in_array($caseStatus, ['ACTIVE_MISSING', 'SIGHTING_RECEIVED', 'UNDER_REVIEW'], true)) {
                $pdo->prepare('UPDATE missing_person_cases SET status = "PENDING_VERIFICATION" WHERE id = ?')
                    ->execute([$caseId]);
                $pdo->prepare(
                    'INSERT INTO case_status_history (case_id, old_status, new_status, changed_by, note)
                     VALUES (?, ?, "PENDING_VERIFICATION", NULL, ?)'
                )->execute([$caseId, $caseStatus, 'AI candidates generated - awaiting human verification']);
            }

            // Private family notification: new candidate sighting (after AI
            // processing). Explicitly NOT a confirmation of identity.
            $topSim = 0;
            foreach (($result['candidates'] ?? []) as $c) {
                $topSim = max($topSim, (float)($c['similarity'] ?? 0));
            }
            $info = $pdo->prepare(
                'SELECT case_code, person_full_name FROM missing_person_cases WHERE id = ?'
            );
            $info->execute([$caseId]);
            $caseInfo = $info->fetch() ?: [];
            $sightInfo = $pdo->prepare('SELECT location_label, occurred_at FROM sightings WHERE id = ?');
            $sightInfo->execute([$sightingId]);
            $sightInfo2 = $sightInfo->fetch() ?: [];

            $recipients = $pdo->prepare(
                "SELECT f.user_id, t.id AS tg_id FROM family_case_links f
                 LEFT JOIN telegram_accounts t ON t.user_id = f.user_id AND t.is_active = 1
                 WHERE f.case_id = ? AND f.is_authorized_for_notifications = 1"
            );
            $recipients->execute([$caseId]);
            foreach ($recipients->fetchAll() as $r) {
                enqueue_notification(
                    (int)$r['user_id'],
                    $r['tg_id'] ? (int)$r['tg_id'] : null,
                    'NEW_CANDIDATE_SIGHTING',
                    'New possible sighting - case ' . ($caseInfo['case_code'] ?? ''),
                    [
                        'case_code' => $caseInfo['case_code'] ?? '',
                        'person_name' => $caseInfo['person_full_name'] ?? '',
                        'sighting_location' => $sightInfo2['location_label'] ?? 'not provided',
                        'sighting_time' => $sightInfo2['occurred_at'] ?? null,
                        'similarity_percent' => round($topSim * 100, 1),
                        'portal_url' => env('APP_URL', 'http://localhost') . '/family/index.php',
                    ]
                );
            }
        }
        $pdo->commit();
        audit_log(current_user_id(), 'AI_RESULT_INGESTED', 'sighting', (string)$sightingId,
                  ['job' => $job['id'], 'candidates' => $candCount]);
    } catch (Throwable $e) {
        if ($pdo->inTransaction()) {
            $pdo->rollBack();
        }
        error_log('[FindTrack] ingest failed: ' . $e->getMessage());
        echo json_encode(['ok' => false, 'error' => 'Ingest failed: ' . $e->getMessage()]);
        exit;
    }
}

echo json_encode([
    'ok'    => true,
    'job'   => [
        'id'      => $job['id'],
        'status'  => $job['status'],
        'progress' => $job['progress_message'] ?? '',
        'error'   => $job['error_message'] ?? '',
        'candidates' => $job['status'] === 'COMPLETED' ? (int)db()->query(
            'SELECT COUNT(*) c FROM ai_match_candidates WHERE job_id = ' . db()->quote($job['id']))->fetch()['c'] : 0,
        'poll_error' => $remote['poll_error'] ?? '',
    ],
]);
