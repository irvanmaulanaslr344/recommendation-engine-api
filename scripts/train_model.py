import argparse

from app.core.logging import get_logger, setup_logging
from app.database.session import SessionLocal
from app.ml.model_manager import ModelManager

setup_logging(debug=False)
logger = get_logger(__name__)


def main() -> None:
    # Jalankan training Cosine Similarity secara terpisah dari HTTP request (CLI / Scheduled Job)
    parser = argparse.ArgumentParser(description="Train Item-Based Collaborative Filtering model")
    parser.add_argument("--top-k", type=int, default=50, help="Jumlah Top-K item serupa per item")
    args = parser.parse_args()

    with SessionLocal() as db:
        result = ModelManager(db).train_and_activate(top_k=args.top_k)
        logger.info(
            "Training sukses -> version=%s | interactions=%d | items=%d | pairs=%d | duration=%.3fs",
            result.model_version,
            result.interaction_count,
            result.item_count,
            result.similarity_pairs,
            result.duration_seconds,
        )


if __name__ == "__main__":
    main()