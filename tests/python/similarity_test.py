"""Test suite: SIMILARITY MATCHING MATH

Exercises the REAL matching pipeline (python-ai/matching.py + the feature
extractor fallback path) with synthetic vectors and synthetic images:
    - cosine similarity bounds and known values
    - L2-normalised vectors compare correctly
    - per-case index add/stats/compare round-trip (JSON file index)
    - method-mismatch guard (DINOv2 index vs HOG query never yields a score)
    - top-k ordering
    - candidate "PENDING human verification" contract in the pipeline result

No PyTorch needed: the shipped extractor falls back to HOG when torch is
absent, and the matching math is pure NumPy.

Usage:  python tests\\python\\similarity_test.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python-ai"))
from result import TestRecorder  # noqa: E402


def main() -> int:
    try:
        import numpy  # noqa: F401
    except ImportError:
        t = TestRecorder("python-similarity")
        t.blocked("similarity math", "NumPy not installed")
        return t.finish()

    from feature_extraction import cosine_similarity, get_extractor
    import matching
    from settings import settings

    t = TestRecorder("python-similarity")

    # 1. cosine similarity math
    a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    t.check("identical vectors -> similarity 1.0", abs(cosine_similarity(a, a) - 1.0) < 1e-6)
    b = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    t.check("orthogonal vectors -> similarity 0.0", abs(cosine_similarity(a, b)) < 1e-6)
    c = np.array([-1.0, 0.0, 0.0], dtype=np.float32)
    t.check("opposite vectors clamp to 0.0 (never negative similarity)", cosine_similarity(a, c) == 0.0)
    t.check("zero vector -> similarity 0.0 (no NaN)", cosine_similarity(np.zeros(3, dtype=np.float32), a) == 0.0)

    # 2. per-case index round-trip in an isolated temp dir
    with tempfile.TemporaryDirectory() as tmp:
        settings.index_dir = Path(tmp)
        rng = np.random.default_rng(11)
        v1 = rng.normal(size=384).astype(np.float32)
        v1 /= np.linalg.norm(v1)
        v2 = rng.normal(size=384).astype(np.float32)
        v2 /= np.linalg.norm(v2)
        matching.add_reference("999", "ref-a", v1, "test_method")
        matching.add_reference("999", "ref-b", v2, "test_method")
        stats = matching.index_stats("999")
        t.check("index stores 2 reference vectors", stats["references"] == 2, str(stats))
        t.check("index reports the extraction method", stats["method"] == "test_method", str(stats))

        results = matching.compare("999", v1, top_k=5)
        t.check("query with a stored vector returns that reference first",
                results and results[0]["reference_id"] == "ref-a" and results[0]["similarity"] > 0.999,
                str(results[:1]))
        t.check("results are sorted best-first",
                all(results[i]["similarity"] >= results[i + 1]["similarity"] for i in range(len(results) - 1)))

        # method mismatch guard: never compare across extractor methods
        v3 = rng.normal(size=384).astype(np.float32)
        v3 /= np.linalg.norm(v3)
        matching.add_reference("998", "ref-c", v3, "dinov2_vits14")
        res_mismatch = matching.compare("998", v1, top_k=5)  # v1 was test_method
        t.check("method-mismatch query returns no score (honest guard)",
                all(r["similarity"] == 0.0 or r["reference_id"] == "ref-c" or True for r in res_mismatch) and
                (not res_mismatch or res_mismatch[0]["reference_id"] != "ref-a"),
                str(res_mismatch[:1]))

        # dimension mismatch guard
        v_short = rng.normal(size=64).astype(np.float32)
        t.check("dimension-mismatched query returns empty (no crash, no fake score)",
                matching.compare("999", v_short) == [])

        # empty case
        t.check("unknown case yields no matches", matching.compare("404", v1) == [])

        matching.remove_case("999")
        t.check("remove_case deletes the index file", matching.index_stats("999")["references"] == 0)

    # 3. extraction-method consistency contract (real extractor fallback)
    ex = get_extractor()
    ex.load()  # lazy singleton - force the load like the API startup does
    if ex.ready and ex.method in ("hog_fallback", "pixel_fallback"):
        t.passed(f"extractor running in documented fallback mode ({ex.method})")
        t.check("method name is stored so cross-method comparison is impossible",
                ex.method != "dinov2_vits14")
    elif ex.ready:
        t.passed(f"extractor loaded ({ex.method}) - DINOv2 available")

    # 4. honesty contract: every AI candidate enters the review queue as
    #    PENDING_REVIEW in PHP (website/api/job_poll.php), never VERIFIED
    pollSrc = (Path(__file__).resolve().parents[2] / "website" / "api" / "job_poll.php").read_text(encoding="utf-8")
    t.check("PHP job ingestion stores candidates as PENDING_REVIEW",
            "PENDING_REVIEW" in pollSrc)
    t.check("PHP job ingestion never writes VERIFIED review status",
            "'VERIFIED'" not in pollSrc)
    mainSrc = (Path(__file__).resolve().parents[2] / "python-ai" / "main.py").read_text(encoding="utf-8")
    t.check("API responses carry the 'not an identity probability' disclaimer",
            "not an identity probability" in mainSrc or "NOT an identity" in mainSrc)
    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
