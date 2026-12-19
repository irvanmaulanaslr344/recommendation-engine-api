from collections import defaultdict
from collections.abc import Sequence
import math

import pandas as pd

from app.ml.matrix_builder import build_user_item_matrix
from app.ml.recommender import generate_item_based_recommendations
from app.ml.similarity import compute_top_k_similarities


def evaluate_top_k_metrics(
    records: Sequence[tuple[int, int, float, int]],
    k: int = 10,
    top_k_sim: int = 50,
    relevance_threshold: float = 4.0,
    test_ratio: float = 0.2,
    max_eval_users: int = 150,
) -> dict[str, float | int]:
    # Evaluasi Precision@K, Recall@K, dan NDCG@K menggunakan split kronologis anti data leakage
    if len(records) < 20:
        return {
            "k": k,
            "evaluated_users": 0,
            "precision_at_k": 0.0,
            "recall_at_k": 0.0,
            "ndcg_at_k": 0.0,
        }

    df = pd.DataFrame(records, columns=["user_id", "item_id", "rating", "timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    split_idx = int(len(df) * (1.0 - test_ratio))
    train_df = df.iloc[:split_idx]
    test_df = df.iloc[split_idx:]

    if train_df.empty or test_df.empty:
        return {
            "k": k,
            "evaluated_users": 0,
            "precision_at_k": 0.0,
            "recall_at_k": 0.0,
            "ndcg_at_k": 0.0,
        }

    train_tuples = list(
        zip(
            train_df["user_id"].astype(int),
            train_df["item_id"].astype(int),
            train_df["rating"].astype(float),
        )
    )
    train_matrix = build_user_item_matrix(train_tuples)
    sim_pairs = compute_top_k_similarities(train_matrix, top_k=top_k_sim)

    neighbors_by_item: dict[int, list[tuple[int, int, float]]] = defaultdict(list)
    for item_a, item_b, score in sim_pairs:
        neighbors_by_item[item_a].append((item_a, item_b, score))

    train_prefs: dict[int, dict[int, float]] = defaultdict(dict)
    for uid, iid, rating in train_tuples:
        train_prefs[uid][iid] = rating

    test_relevant: dict[int, set[int]] = defaultdict(set)
    for row in test_df.itertuples(index=False):
        if float(row.rating) >= relevance_threshold:
            test_relevant[int(row.user_id)].add(int(row.item_id))

    candidate_users = [uid for uid in test_relevant if uid in train_prefs][:max_eval_users]
    precisions: list[float] = []
    recalls: list[float] = []
    ndcgs: list[float] = []

    for uid in candidate_users:
        relevant_items = test_relevant[uid]
        if not relevant_items:
            continue

        user_pref = train_prefs[uid]
        consumed = set(user_pref.keys())
        candidates: list[tuple[int, int, float]] = []
        for source_iid in consumed:
            candidates.extend(neighbors_by_item.get(source_iid, []))

        recs = generate_item_based_recommendations(
            user_preferences=user_pref,
            consumed_item_ids=consumed,
            candidate_similarities=candidates,
            top_n=k,
        )
        if not recs:
            continue

        hits = [1 if rec.item_id in relevant_items else 0 for rec in recs]
        hit_count = sum(hits)

        precisions.append(hit_count / k)
        recalls.append(hit_count / len(relevant_items))

        dcg = sum(hit / math.log2(idx + 2) for idx, hit in enumerate(hits))
        ideal_hits = [1] * min(len(relevant_items), k)
        idcg = sum(hit / math.log2(idx + 2) for idx, hit in enumerate(ideal_hits))
        ndcgs.append(dcg / idcg if idcg > 0 else 0.0)

    count = len(precisions)
    return {
        "k": k,
        "evaluated_users": count,
        "precision_at_k": round(sum(precisions) / count, 4) if count else 0.0,
        "recall_at_k": round(sum(recalls) / count, 4) if count else 0.0,
        "ndcg_at_k": round(sum(ndcgs) / count, 4) if count else 0.0,
    }