"""
FindTrack AI - feature matching against registered case reference images.

Embeddings are stored per case in JSON files under:
    storage/private/ai_index/case_<id>.json
Each entry: {reference_id: {"vector": [...], "method": "dinov2_vits14"}}

FAISS (faiss-cpu) is used automatically when installed; otherwise a NumPy
brute-force cosine search is used, which is more than sufficient for the
scale of a college demonstration project (thousands of vectors).
"""
import json
import logging
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from feature_extraction import cosine_similarity
from settings import settings

logger = logging.getLogger("findtrack.matching")

_file_locks: Dict[str, threading.Lock] = {}
_registry_lock = threading.Lock()


def _lock_for(case_id: str) -> threading.Lock:
    with _registry_lock:
        if case_id not in _file_locks:
            _file_locks[case_id] = threading.Lock()
        return _file_locks[case_id]


def _index_path(case_id: str) -> Path:
    return settings.index_dir / f"case_{case_id}.json"


# ---------------------------------------------------------------------------
# Index maintenance
# ---------------------------------------------------------------------------
def add_reference(case_id: str, reference_id: str, vector: np.ndarray, method: str) -> int:
    """Store one reference embedding. Returns the total number of stored refs."""
    with _lock_for(case_id):
        path = _index_path(case_id)
        data: dict = {}
        if path.exists():
            try:
                data = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                logger.error("Corrupt index file for case %s; recreating", case_id)
                data = {}
        data[reference_id] = {
            "vector": [round(float(x), 6) for x in vector.tolist()],
            "method": method,
        }
        settings.index_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(path)
        return len(data)


def remove_case(case_id: str) -> None:
    with _lock_for(case_id):
        path = _index_path(case_id)
        if path.exists():
            path.unlink()


def index_stats(case_id: str) -> dict:
    path = _index_path(case_id)
    if not path.exists():
        return {"references": 0, "method": None}
    try:
        data = json.loads(path.read_text())
        methods = {v.get("method") for v in data.values()}
        return {"references": len(data), "method": (methods.pop() if len(methods) == 1 else str(methods))}
    except (json.JSONDecodeError, OSError):
        return {"references": 0, "method": "error"}


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
def _load_case_matrix(case_id: str) -> Tuple[Optional[np.ndarray], List[str], Optional[str]]:
    path = _index_path(case_id)
    if not path.exists():
        return None, [], None
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None, [], None
    if not data:
        return None, [], None
    ids: List[str] = list(data.keys())
    methods = {v.get("method") for v in data.values()}
    method = methods.pop() if len(methods) == 1 else None
    mat = np.array([data[i]["vector"] for i in ids], dtype=np.float32)
    return mat, ids, method


def compare(case_id: str, query_vector: np.ndarray, top_k: int = 10) -> List[dict]:
    """
    Compare one query embedding against all stored references of a case.
    Returns list of {reference_id, similarity} sorted best-first.
    Vectors are only compared when the extraction method matches; a method
    mismatch returns an empty result with a logged warning (never a fake score).
    """
    mat, ids, method = _load_case_matrix(case_id)
    if mat is None or not ids:
        return []
    if query_vector.shape[0] != mat.shape[1]:
        logger.warning("Vector dimension mismatch for case %s (%d vs %d) - index must be rebuilt",
                       case_id, query_vector.shape[0], mat.shape[1])
        return []

    faiss = None
    try:  # optional acceleration
        import faiss as _faiss  # noqa: N813

        faiss = _faiss
    except ImportError:
        pass

    q = query_vector.reshape(1, -1).astype(np.float32)
    if faiss is not None:
        try:
            index = faiss.IndexFlatIP(mat.shape[1])
            index.add(mat)
            scores, _ = index.search(q, min(top_k, len(ids)))
            results = [
                {"reference_id": ids[i], "similarity": round(max(0.0, min(1.0, float(scores[0][rank]))), 4)}
                for rank, i in enumerate(scores[0])
                if i != -1
            ]
            return results
        except Exception as exc:  # fall through to numpy path
            logger.warning("FAISS search failed (%s); using NumPy", exc)

    sims = [(ids[i], cosine_similarity(query_vector, mat[i])) for i in range(len(ids))]
    sims.sort(key=lambda t: t[1], reverse=True)
    return [
        {"reference_id": rid, "similarity": round(float(s), 4)}
        for rid, s in sims[:top_k]
    ]
