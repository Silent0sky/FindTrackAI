<?php
/**
 * FindTrack AI - CSV export of a case's sightings + candidates + decisions.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$caseId = (int)($_GET['case_id'] ?? 0);
$stmt = db()->prepare('SELECT * FROM missing_person_cases WHERE id = ?');
$stmt->execute([$caseId]);
$case = $stmt->fetch();
if (!$case) {
    http_response_code(404);
    exit('Case not found');
}

header('Content-Type: text/csv; charset=utf-8');
header('Content-Disposition: attachment; filename="findtrack_' . $case['case_code'] . '_report.csv"');

$out = fopen('php://output', 'w');
fwrite($out, "FindTrack AI report for case {$case['case_code']} ({$case['person_full_name']}) - generated " . date('Y-m-d H:i') . "\n");
fwrite($out, "Similarity values are visual similarity measures, NOT identity probabilities.\n\n");
fputcsv($out, ['sighting_id', 'source_type', 'location', 'lat', 'lng', 'occurred_at', 'sighting_status',
               'candidate_id', 'similarity_percent', 'above_threshold', 'frame_ts_seconds', 'candidate_review_status', 'decision_reason']);

$rows = db()->prepare(
    'SELECT s.id AS sid, s.source_type, s.location_label, s.lat, s.lng, s.occurred_at, s.status AS sstatus,
            m.id AS cid, m.similarity, m.is_above_threshold, m.frame_ts_seconds, m.review_status, rd.reason
     FROM sightings s
     LEFT JOIN ai_match_candidates m ON m.sighting_id = s.id
     LEFT JOIN review_decisions rd ON rd.candidate_id = m.id
     WHERE s.case_id = ?
     ORDER BY s.id, m.similarity DESC'
);
$rows->execute([$caseId]);
foreach ($rows->fetchAll() as $r) {
    fputcsv($out, [
        $r['sid'], $r['source_type'], $r['location_label'], $r['lat'], $r['lng'], $r['occurred_at'], $r['sstatus'],
        $r['cid'], $r['similarity'] !== null ? round((float)$r['similarity'] * 100, 1) : '', $r['is_above_threshold'],
        $r['frame_ts_seconds'], $r['review_status'], $r['reason'],
    ]);
}
audit_log(current_user_id(), 'REPORT_EXPORT', 'case', (string)$caseId, []);
fclose($out);
