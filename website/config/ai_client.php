<?php
/**
 * FindTrack AI - client for the local Python AI service (FastAPI on 127.0.0.1:8001).
 *
 * Calls are made SERVER-SIDE with cURL so the AI API key never reaches the
 * browser. The Apache /ai/ reverse proxy exists for optional same-origin use;
 * this client always talks directly over loopback for maximum control.
 */
declare(strict_types=1);

function ai_base_url(): string
{
    return 'http://' . env('AI_HOST', '127.0.0.1') . ':' . env('AI_PORT', '8001');
}

function ai_api_key(): string
{
    return env('AI_API_KEY', '');
}

/**
 * @param array $fields  regular form fields
 * @param array $files   ['field_name' => absolute_path] sent as multipart
 */
function ai_request(string $method, string $path, array $fields = [], array $files = [], int $timeout = 120): array
{
    $ch = curl_init(ai_base_url() . $path);
    if ($ch === false) {
        return ['ok' => false, 'error' => 'Could not initialise cURL'];
    }
    $headers = ['X-API-Key: ' . ai_api_key(), 'Accept: application/json'];
    if ($files) {
        // multipart
        foreach ($fields as $k => $v) {
            $fields[$k] = $v;
        }
        foreach ($files as $k => $path) {
            if (function_exists('curl_file_create')) {
                $fields[$k] = curl_file_create($path);
            } else {
                $fields[$k] = '@' . $path;
            }
        }
        curl_setopt($ch, CURLOPT_POSTFIELDS, $fields);
    } elseif ($method === 'POST') {
        $headers[] = 'Content-Type: application/json';
        curl_setopt($ch, CURLOPT_POSTFIELDS, json_encode($fields));
    }
    curl_setopt_array($ch, [
        CURLOPT_CUSTOMREQUEST  => $method,
        CURLOPT_HTTPHEADER     => $headers,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 5,
        CURLOPT_TIMEOUT        => $timeout,
    ]);
    $body = curl_exec($ch);
    $errno = curl_errno($ch);
    $error = curl_error($ch);
    $status = (int)curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    curl_close($ch);

    if ($errno) {
        return ['ok' => false, 'http' => 0, 'error' => 'AI service unreachable (' . $error . '). Is it running?'];
    }
    $decoded = json_decode((string)$body, true);
    if (!is_array($decoded)) {
        return ['ok' => false, 'http' => $status, 'error' => 'AI service returned an unreadable response'];
    }
    if ($status >= 400) {
        $decoded['ok'] = false;
        $decoded['http'] = $status;
        return $decoded;
    }
    return ['ok' => true, 'http' => $status] + $decoded;
}

function ai_health(int $timeout = 6): array
{
    return ai_request('GET', '/health', [], [], $timeout);
}

function ai_index_reference(string $caseId, string $referenceUuid, string $absPath): array
{
    return ai_request('POST', '/index-reference', ['case_id' => $caseId, 'reference_id' => $referenceUuid], ['file' => $absPath], 180);
}

function ai_process_image(string $caseId, string $sightingId, string $absPath): array
{
    return ai_request('POST', '/process-image', ['case_id' => $caseId, 'sighting_id' => $sightingId], ['file' => $absPath], 180);
}

function ai_process_video(string $caseId, string $sightingId, string $absPath): array
{
    return ai_request('POST', '/process-video', ['case_id' => $caseId, 'sighting_id' => $sightingId], ['file' => $absPath], 300);
}

function ai_job_status(string $jobId): array
{
    return ai_request('GET', '/job-status/' . urlencode($jobId), [], [], 30);
}

function ai_compare_candidate(string $caseId, string $absPath): array
{
    return ai_request('POST', '/compare-candidate', ['case_id' => $caseId], ['file' => $absPath], 180);
}

function ai_camera_status(): array
{
    return ai_request('GET', '/camera-status', [], [], 10);
}

/** Submit a stored sighting media file to the AI pipeline. Returns [ok, jobId, error]. */
function ai_submit_sighting(array $media, string $caseId, string $sightingId): array
{
    $kind = $media['kind_db'] === 'SIGHTING_VIDEO' ? 'video' : 'image';
    $res = $kind === 'video'
        ? ai_process_video($caseId, $sightingId, $media['abs_path'])
        : ai_process_image($caseId, $sightingId, $media['abs_path']);
    if (!($res['ok'] ?? false)) {
        return [false, '', $res['error'] ?? ($res['detail'] ?? 'AI service error')];
    }
    return [true, (string)($res['job_id'] ?? ''), ''];
}
