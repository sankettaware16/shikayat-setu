"""Routing, urgency and repeat decisions. Plain arithmetic on Param 2 Embedding vectors.

The app and the evaluation both call these functions, so the numbers in evaluation/RESULTS.md
describe exactly what the product does.
"""
import numpy as np

from . import config


def rank_departments(query, catalogue_vecs, catalogue_departments):
    """Ranks departments by their best-matching problem line in the catalogue.

    Returns [(department, similarity, index of the matched line)], best first.
    """
    sims = catalogue_vecs @ query
    best = {}
    for index, department in enumerate(catalogue_departments):
        if department not in best or sims[index] > sims[best[department]]:
            best[department] = index
    ranked = [(department, float(sims[index]), index) for department, index in best.items()]
    return sorted(ranked, key=lambda item: -item[1])


def margin(ranked):
    """Gap between the best and second-best department. Small gap: the routing is unsure."""
    return ranked[0][1] - ranked[1][1] if len(ranked) > 1 else 1.0


def needs_review(ranked):
    """True when the routing should be checked by an officer: a near tie, or no good match at all."""
    return margin(ranked) < config.REVIEW_MARGIN or ranked[0][1] < config.MIN_MATCH


def urgency(query, signal_vecs):
    """Similarity to the closest urgent signal, and which signal it was."""
    sims = signal_vecs @ query
    index = int(np.argmax(sims))
    return float(sims[index]), index


def find_duplicate(query, vecs, wards, ward, threshold=config.DUPLICATE_THRESHOLD, use_ward=True):
    """Finds the most similar earlier complaint that could be the same incident.

    A complaint in a different known ward is never the same incident. Returns (index, similarity)
    or None when nothing reaches the threshold.
    """
    if len(vecs) == 0:
        return None
    sims = vecs @ query
    if use_ward and ward:
        other_ward = np.array([bool(w) and w != ward for w in wards])
        sims = np.where(other_ward, -1.0, sims)
    best = int(np.argmax(sims))
    if sims[best] < threshold:
        return None
    return best, float(sims[best])
