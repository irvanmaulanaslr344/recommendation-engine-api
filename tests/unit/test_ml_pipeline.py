from pydantic import ValidationError
import pytest

from app.ml.evaluator import evaluate_top_k_metrics
from app.ml.matrix_builder import build_user_item_matrix
from app.ml.recommender import generate_item_based_recommendations
from app.ml.similarity import compute_top_k_similarities
from app.models.interaction import InteractionType
from app.schemas.interaction import InteractionCreateRequest


def test_build_user_item_matrix_shape_and_values() -> None:
    # Verifikasi pembentukan sparse User-Item Matrix dari data rating
    records = [(1, 10, 5.0), (1, 20, 4.0), (2, 10, 5.0), (2, 30, 2.0)]
    ui = build_user_item_matrix(records)

    assert ui.matrix.shape == (2, 3)
    assert ui.user_ids == [1, 2]
    assert ui.item_ids == [10, 20, 30]
    assert ui.interaction_count == 4


def test_build_user_item_matrix_rejects_empty_records() -> None:
    # Pastikan matrix builder melempar ValueError saat data kosong
    with pytest.raises(ValueError):
        build_user_item_matrix([])


def test_cosine_similarity_identifies_identical_pattern() -> None:
    # Item 10 dan 20 memiliki vektor rating identik sehingga cosine similarity = 1.0
    records = [
        (1, 10, 5.0),
        (1, 20, 5.0),
        (2, 10, 4.0),
        (2, 20, 4.0),
        (3, 30, 5.0),
    ]
    ui = build_user_item_matrix(records)
    pairs = compute_top_k_similarities(ui, top_k=5)

    pair_map = {(a, b): score for a, b, score in pairs}
    assert pair_map[(10, 20)] == pytest.approx(1.0, abs=1e-4)
    assert pair_map[(20, 10)] == pytest.approx(1.0, abs=1e-4)
    # Tidak boleh ada kemiripan item terhadap dirinya sendiri
    assert all(a != b for a, b, _ in pairs)


def test_generate_item_based_recommendations_excludes_consumed_and_ranks() -> None:
    # Verifikasi pengurutan skor Top-N dan pengecualian item yang sudah dikonsumsi
    user_prefs = {10: 5.0}
    consumed = {10, 99}
    candidates = [
        (10, 20, 0.90),
        (10, 30, 0.45),
        (10, 99, 0.99),  # Sudah dikonsumsi, wajib dibuang
    ]

    recs = generate_item_based_recommendations(
        user_preferences=user_prefs,
        consumed_item_ids=consumed,
        candidate_similarities=candidates,
        top_n=5,
        source_titles={10: "Star Wars"},
    )

    assert [r.item_id for r in recs] == [20, 30]
    assert recs[0].score > recs[1].score
    assert "Star Wars" in recs[0].reason


def test_evaluate_top_k_metrics_returns_valid_bounds() -> None:
    # Verifikasi Precision@K, Recall@K, dan NDCG@K berada di rentang [0.0, 1.0]
    records = []
    ts = 1_700_000_000
    for uid in range(1, 11):
        for iid in (1, 2, 3, 4):
            ts += 100
            records.append((uid, iid, 5.0, ts))

    metrics = evaluate_top_k_metrics(records, k=3, top_k_sim=5)
    assert metrics["k"] == 3
    assert 0.0 <= metrics["precision_at_k"] <= 1.0
    assert 0.0 <= metrics["recall_at_k"] <= 1.0
    assert 0.0 <= metrics["ndcg_at_k"] <= 1.0


def test_interaction_schema_rating_validation() -> None:
    # Validasi aturan RATING (1-5 wajib diisi) dan VIEW (rating harus kosong)
    valid_rating = InteractionCreateRequest(
        item_id=1, interaction_type=InteractionType.RATING, rating=4.5
    )
    assert valid_rating.rating == 4.5

    with pytest.raises(ValidationError):
        InteractionCreateRequest(item_id=1, interaction_type=InteractionType.RATING, rating=6.0)

    with pytest.raises(ValidationError):
        InteractionCreateRequest(item_id=1, interaction_type=InteractionType.RATING, rating=None)

    with pytest.raises(ValidationError):
        InteractionCreateRequest(item_id=1, interaction_type=InteractionType.VIEW, rating=3.0)