"""Stage 3 - cosine similarity matching against approved reference embeddings."""
import numpy as np


def cosine_similarity(a, b):
    """Cosine similarity of two (assumed normalized) vectors, clipped to [0,1]."""
    if a is None or b is None:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-10:
        return 0.0
    return float(np.clip(np.dot(a, b) / denom, -1.0, 1.0))


def best_match(query_vec, references, threshold):
    """references: list of dicts {image_id, missing_person_id, vector}.
    Returns (best_dict, score) or (None, 0.0)."""
    best, best_score = None, 0.0
    if query_vec is None:
        return None, 0.0
    for ref in references:
        score = cosine_similarity(query_vec, ref["vector"])
        if score > best_score:
            best, best_score = ref, score
    if best is None or best_score < threshold:
        return None, float(best_score)
    return best, float(best_score)


def rank_matches(query_vec, references, top_k=5):
    scored = []
    for ref in references:
        scored.append((ref, cosine_similarity(query_vec, ref["vector"])))
    scored.sort(key=lambda t: t[1], reverse=True)
    return [(r, float(s)) for r, s in scored[:top_k]]
