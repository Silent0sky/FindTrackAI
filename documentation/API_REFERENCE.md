# FindTrack AI - AI API Reference

Base URL (internal): `http://127.0.0.1:8001`
Same-origin route through Apache: `/ai/...` (e.g. `/ai/health`).

Auth: every endpoint except `GET /health` requires the header

```
X-API-Key: <AI_API_KEY from config\.env>
```

Errors: `401` bad key, `413` too large, `415` unsupported media type,
`429` rate limited (90 POST/min/IP), `503` models not ready, `404` unknown job.
Failures never produce fabricated results.

---

## GET /health  (no key)

```json
{
  "ok": true, "service": "FindTrack AI", "version": "1.0.0",
  "device": {"configured": "auto", "cuda_available": true,
             "gpu_name": "Quadro P4000", "detector_device": "cuda"},
  "models": {"yolo": {"ready": true, "device": "cuda"},
             "features": {"ready": true, "method": "dinov2_vits14"}},
  "queue": {"COMPLETED": 3}, "storage_writable": true,
  "limits": {"max_image_mb": 15, "max_video_mb": 200, "max_video_seconds": 120,
             "frame_interval_seconds": 2, "max_frames": 150},
  "disclaimer": "All candidate matches are PENDING HUMAN VERIFICATION..."
}
```

## POST /detect-person  (multipart: file=jpg/png/webp)

Synchronous YOLO person detection on one image, no matching.

```json
{"ok": true, "persons_detected": 2,
 "boxes": [{"x1": 342, "y1": 88, "x2": 512, "y2": 486, "confidence": 0.87}],
 "device_used": "cuda"}
```

## POST /index-reference  (multipart: file, case_id, reference_id)

Extracts a feature vector for a case reference photo (largest detected person
crop, else whole image) and stores it in the per-case index
(`storage/private/ai_index/case_<id>.json`).
Returns `{"ok": true, "reference_id": "...", "method": "dinov2_vits14",
"vector_dim": 384, "note": "Indexed person crop (largest of 2 detected)"}`.

## POST /process-image  (multipart: file, case_id, sighting_id?)

Queues the full image pipeline. Returns
`{"ok": true, "job_id": "<64hex>", "status": "QUEUED", "poll": "/job-status/<job_id>"}`.

## POST /process-video  (multipart: file, case_id, sighting_id?)

Queues the video pipeline (duration probe -> frame sampling -> per-frame
detection + matching). Same response shape. Videos longer than
`MAX_VIDEO_SECONDS` fail the job before decoding.

## GET /job-status/{job_id}

```json
{"job_id": "...", "status": "COMPLETED", "progress": "Completed", "error": null,
 "result": {
   "media_kind": "VIDEO", "frames_analyzed": 31, "persons_detected": 12,
   "feature_method": "dinov2_vits14", "device_used": "cuda",
   "similarity_threshold": 0.55,
   "case_index": {"references": 2, "method": "dinov2_vits14"},
   "candidates": [
     {"reference_id": "9b1c...", "similarity": 0.718, "above_threshold": true,
      "bbox": [302, 74, 508, 512], "person_confidence": 0.91,
      "frame_ts": 14.0, "crop_path": "ai_crops/<job>/crop_ref9b1c....jpg"}
   ],
   "processing_ms": 18234,
   "disclaimer": "Similarity scores are visual similarity measures, NOT identity probabilities."
 }}
```

Statuses: QUEUED -> PROCESSING -> COMPLETED | FAILED (error explains why).
The PHP portal polls this endpoint (via `api/job_poll.php`) and ingests the
candidates into `ai_jobs` / `ai_analysis` / `ai_match_candidates` once.

## POST /compare-candidate  (multipart: file, case_id)

Synchronous quick compare against the case index (used by the "Quick AI
compare" box on the case page). Returns `top_matches` (max 5) with
`reference_id` + `similarity`, plus `persons_detected`, `feature_method`,
`device_used`.

## POST /camera-heartbeat  (JSON)

`{"session_id","camera_id","camera_name","camera_type","operator","action"}`
with action in HEARTBEAT | CAPTURE_PHOTO | RECORD_VIDEO | SESSION_END.
Registers/updates a capture session in the camera registry.

## GET /camera-status

`{"active_sessions": [...], "recent_sessions": [...], "note": "..."}` -
browser cameras do not stream video to this service; sessions appear here
through their heartbeats while the capture page is open.

---

### PHP-side integration map

| PHP function (config/ai_client.php) | Endpoint |
|---|---|
| `ai_health()` | GET /health |
| `ai_index_reference()` | POST /index-reference |
| `ai_process_image()` / `ai_process_video()` | POST /process-image|video |
| `ai_job_status()` | GET /job-status/{id} |
| `ai_compare_candidate()` | POST /compare-candidate |
| `ai_camera_status()` | GET /camera-status |
