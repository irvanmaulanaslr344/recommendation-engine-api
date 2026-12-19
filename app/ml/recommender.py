from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ScoredRecommendation:
    item_id: int
    score: float
    reason: str


def generate_item_based_recommendations(
    user_preferences: dict[int, float],
    consumed_item_ids: set[int],
    candidate_similarities: Sequence[tuple[int, int, float]],
    top_n: int = 10,
    source_titles: dict[int, str] | None = None,
    shrinkage: float = 0.5,
) -> list[ScoredRecommendation]:
    # Hitung skor Top-N Item-Based Collaborative Filtering dengan shrinkage agar bebas bias 1 tetangga
    if not user_preferences or not candidate_similarities or top_n <= 0:
        return []

    weighted_sums: dict[int, float] = defaultdict(float)
    sim_sums: dict[int, float] = defaultdict(float)
    best_source: dict[int, tuple[int, float]] = {}

    for source_id, candidate_id, sim_score in candidate_similarities:
        if candidate_id in consumed_item_ids or sim_score <= 0.0:
            continue
        pref_weight = user_preferences.get(source_id)
        if pref_weight is None:
            continue

        contribution = sim_score * pref_weight
        weighted_sums[candidate_id] += contribution
        sim_sums[candidate_id] += abs(sim_score)

        current_best = best_source.get(candidate_id)
        if current_best is None or contribution > current_best[1]:
            best_source[candidate_id] = (source_id, contribution)

    scored_items: list[ScoredRecommendation] = []
    for candidate_id, numerator in weighted_sums.items():
        denominator = sim_sums[candidate_id] + shrinkage
        # Normalisasi ke rentang (0.0, 1.0] berdasarkan skala rating maksimum 5.0
        normalized_score = round(min(numerator / denominator / 5.0, 1.0), 4)

        top_source_id = best_source[candidate_id][0]
        if source_titles and top_source_id in source_titles:
            reason = f"Similar to '{source_titles[top_source_id]}' which you liked"
        else:
            reason = "Similar to movies you rated highly"

        scored_items.append(
            ScoredRecommendation(
                item_id=candidate_id,
                score=normalized_score,
                reason=reason,
            )
        )

    scored_items.sort(key=lambda rec: (-rec.score, rec.item_id))
    return scored_items[:top_n]