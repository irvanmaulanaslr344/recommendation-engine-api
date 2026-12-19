from contextlib import contextmanager
import time
import tracemalloc
from typing import Callable

from sqlalchemy import event, select, text

from app.cache.redis_client import redis_client
from app.database.session import SessionLocal, engine
from app.models.item_similarity import ItemSimilarity
from app.models.user import User
from app.services.item_service import ItemService
from app.services.recommendation_service import RecommendationService


@contextmanager
def count_sql_queries():
    # Hitung jumlah statement SQL yang dieksekusi engine untuk mendeteksi N+1 query
    counter = {"queries": 0}

    def before_cursor_execute(*_args, **_kwargs) -> None:
        counter["queries"] += 1

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


def measure_operation(label: str, func: Callable[[], object]) -> None:
    # Ukur durasi eksekusi, puncak alokasi memori, dan jumlah query SQL
    tracemalloc.start()
    with count_sql_queries() as counter:
        start = time.perf_counter()
        func()
        elapsed_ms = (time.perf_counter() - start) * 1000
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(
        f"{label:<36} | time={elapsed_ms:7.2f} ms | "
        f"sql_queries={counter['queries']:2d} | peak_mem={peak_bytes / 1024:7.1f} KB"
    )


def run_profiling() -> None:
    # Jalankan benchmark Cache MISS vs HIT, cek N+1, dan EXPLAIN ANALYZE query similarity
    with SessionLocal() as db:
        sample_user = db.scalar(select(User).where(User.email == "ml_user_1@movielens.local"))
        sample_sim = db.scalar(select(ItemSimilarity).limit(1))

        if sample_user is None or sample_sim is None:
            print("Data MovieLens atau model aktif belum tersedia. Jalankan import & train dulu.")
            return

        uid = sample_user.user_id
        iid = sample_sim.item_id_a
        version = sample_sim.model_version

        redis_client.delete(f"item:{iid}")
        redis_client.delete_pattern(f"recommendations:{uid}:*")
        redis_client.delete_pattern(f"similar:{iid}:*")
        redis_client.delete_pattern("popular:*")

        print("=== PERFORMANCE & N+1 QUERY PROFILING ===")
        measure_operation("GET /items/{id} (Cache MISS)", lambda: ItemService(db).get_item(iid))
        measure_operation("GET /items/{id} (Cache HIT)", lambda: ItemService(db).get_item(iid))
        measure_operation(
            "GET /popular (Cache MISS)",
            lambda: RecommendationService(db).get_popular_items(top_n=10),
        )
        measure_operation(
            "GET /popular (Cache HIT)",
            lambda: RecommendationService(db).get_popular_items(top_n=10),
        )
        measure_operation(
            "GET /similar/{id} (Cache MISS)",
            lambda: RecommendationService(db).get_similar_items(item_id=iid, top_n=10),
        )
        measure_operation(
            "GET /similar/{id} (Cache HIT)",
            lambda: RecommendationService(db).get_similar_items(item_id=iid, top_n=10),
        )
        measure_operation(
            "GET /recommendations (Cache MISS)",
            lambda: RecommendationService(db).get_recommendations(user_id=uid, top_n=10),
        )
        measure_operation(
            "GET /recommendations (Cache HIT)",
            lambda: RecommendationService(db).get_recommendations(user_id=uid, top_n=10),
        )

        print("\n=== MYSQL 8.4 EXPLAIN ANALYZE (SIMILAR ITEMS INDEX CHECK) ===")
        explain_rows = db.execute(
            text(
                """
                EXPLAIN ANALYZE
                SELECT i.item_id, i.title, s.similarity_score
                FROM item_similarities s
                JOIN items i ON i.item_id = s.item_id_b
                WHERE s.model_version = :version AND s.item_id_a = :item_id
                ORDER BY s.similarity_score DESC
                LIMIT 10
                """
            ),
            {"version": version, "item_id": iid},
        ).all()
        for row in explain_rows:
            print(row[0])


if __name__ == "__main__":
    run_profiling()