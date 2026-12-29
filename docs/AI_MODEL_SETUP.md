# AI Model Setup Guide

## Pipeline overview

```
camera frame ──► Stage 1: YOLOv8 person detection
                  (boxes + detection confidence, tiny boxes filtered)
             ──► Stage 2: DINOv2 visual feature embedding
                  (person crop → 384-d L2-normalized vector)
             ──► Stage 3: cosine similarity vs approved reference photos
                  (all reference images per person, best match wins)
             ──► Stage 4: candidate result (ranked, deduplicated)
                  stored with crop, camera, timestamp, both scores
             ──► Stage 5: human verification (mandatory)
```

- **Detection confidence** (YOLO) and **visual similarity** (DINOv2 + cosine)
  are stored and displayed **separately**, never merged.
- Only **approved** missing-person records participate in matching.
- Duplicate alerts for the same camera+person are suppressed inside the
  configurable dedupe window (default 30 min).
- **AI similarity is not identity.** Similarity is affected by clothing,
  lighting, pose, image quality and camera angle. No candidate is ever
  auto-confirmed — every one requires an investigator decision.

## Setup

1. Activate the virtual environment.
2. `python scripts/download_models.py` (see `models/README.md` for manual URLs).
3. Restart the server. The dashboard banner shows live model status:
   `YOLO: loaded | DINOv2: loaded | device: cpu|cuda`.
4. Register a missing person with reference photos. On **approval** the app
   computes embeddings automatically. Use the **Re-embed** button on a case if
   you installed DINOv2 afterwards.

## Availability status (honest by design)

`GET /detections/api/status` (and the dashboard) report:

| Field | Meaning |
|---|---|
| `yolo_state` | `loaded` / `failed` (+ reason) |
| `dino_state` | `loaded` / `failed` (+ reason) |
| `reference_embeddings` | vectors currently indexed for matching |
| `matching_ready` | true only when all three are in place |
| `device` | `cpu` or `cuda` (CUDA checked, never assumed) |

If DINOv2 is missing, matching is **disabled explicitly** — the system will
detect people but will not produce candidates, and the UI says so. It never
fabricates detections or matches.

## Tuning thresholds

Admin → Settings (stored in `system_settings`, applied live):

| Setting | Default | Meaning |
|---|---|---|
| `match_threshold` | 0.55 | minimum similarity to record a candidate |
| `alert_threshold` | 0.62 | similarity that triggers a Telegram alert |
| `dedupe_window_min` | 30 | repeat-alert suppression per camera+person |
| `ai_sample_interval` | 1.5 s | seconds between AI frames per camera |
| `detection_retention_days` | 30 | evidence retention (0 = forever) |

Reference points for DINOv2 cosine similarity: the same person seen twice
usually scores **0.55–0.85**; different people usually score **below 0.45**.
Tune on your own data — higher thresholds miss, lower thresholds flood.

## Performance notes

- Live preview and AI run on **separate paths**: MJPEG updates at stream rate;
  AI samples one frame per interval, so video never freezes during inference.
- CPU: budget ~0.3–1.0 s per AI frame (YOLOv8n + DINOv2 ViT-S at 480 px).
  With the default 1.5 s interval, several cameras share one core comfortably.
- GPU (CUDA): automatic when available; set `FINDTRACK_AI_DEVICE=cpu` to force CPU.
- A person crop smaller than `MIN_PERSON_BOX_AREA` (default 2500 px²) is
  ignored as too distant/uncertain.

## Verified in this build

The shipped test-suite verifies similarity math, box filtering, crop logic,
reference caching and the explicit-unavailable behaviour. The end-to-end
pipeline (YOLO detect → DINOv2 embed → cosine match 0.989 self-similarity →
candidate stored → dedupe active) was additionally verified with real model
weights — see `docs/TESTING_REPORT.md`.
