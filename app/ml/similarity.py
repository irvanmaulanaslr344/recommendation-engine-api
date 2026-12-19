import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from app.ml.matrix_builder import UserItemMatrix


def compute_top_k_similarities(
    user_item: UserItemMatrix,
    top_k: int = 50,
    min_similarity: float = 0.0,
) -> list[tuple[int, int, float]]:
    # Hitung Cosine Similarity antar-item dan simpan hanya Top-K tetangga terkuat per item
    num_items = len(user_item.item_ids)
    if num_items < 2:
        return []

    # Transpose ke bentuk (n_items, n_users) agar similarity dihitung antar-item
    item_user_matrix = user_item.matrix.T.tocsr()
    sim_matrix = cosine_similarity(item_user_matrix, dense_output=True)

    # Abaikan kemiripan item dengan dirinya sendiri
    np.fill_diagonal(sim_matrix, -1.0)

    k = min(top_k, num_items - 1)
    pairs: list[tuple[int, int, float]] = []

    for row_idx, source_item_id in enumerate(user_item.item_ids):
        scores = sim_matrix[row_idx]
        if k < num_items:
            top_indices = np.argpartition(scores, -k)[-k:]
        else:
            top_indices = np.arange(num_items)

        sorted_indices = top_indices[np.argsort(scores[top_indices])[::-1]]
        for col_idx in sorted_indices:
            raw_score = float(scores[col_idx])
            if raw_score <= min_similarity:
                break
            # Clamp ke [-1.0, 1.0] agar aman terhadap presisi floating-point di CheckConstraint MySQL
            clamped_score = round(min(max(raw_score, -1.0), 1.0), 6)
            pairs.append((source_item_id, user_item.item_ids[int(col_idx)], clamped_score))

    return pairs