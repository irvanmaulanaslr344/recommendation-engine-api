from datetime import datetime, timezone
from pathlib import Path
import re
import time
import zipfile

import httpx
from sqlalchemy import insert, select, text

from app.core.logging import get_logger, setup_logging
from app.core.security import hash_password
from app.database.session import SessionLocal
from app.models.interaction import Interaction, InteractionType
from app.models.item import Item
from app.models.user import User, UserRole

setup_logging(debug=False)
logger = get_logger(__name__)

MOVIELENS_URL = "https://files.grouplens.org/datasets/movielens/ml-100k.zip"
DATASET_ROOT = Path("data/datasets")
ML_DIR = DATASET_ROOT / "ml-100k"

GENRE_NAMES = [
    "Unknown",
    "Action",
    "Adventure",
    "Animation",
    "Children's",
    "Comedy",
    "Crime",
    "Documentary",
    "Drama",
    "Fantasy",
    "Film-Noir",
    "Horror",
    "Musical",
    "Mystery",
    "Romance",
    "Sci-Fi",
    "Thriller",
    "War",
    "Western",
]


def ensure_dataset_downloaded() -> Path:
    # Unduh dan ekstrak MovieLens 100K secara otomatis jika folder dataset belum tersedia
    required_files = [ML_DIR / "u.item", ML_DIR / "u.user", ML_DIR / "u.data"]
    if all(path.exists() for path in required_files):
        logger.info("Dataset MovieLens 100K sudah tersedia di %s", ML_DIR)
        return ML_DIR

    DATASET_ROOT.mkdir(parents=True, exist_ok=True)
    zip_path = DATASET_ROOT / "ml-100k.zip"

    logger.info("Mengunduh MovieLens 100K dari %s ...", MOVIELENS_URL)
    with httpx.stream("GET", MOVIELENS_URL, follow_redirects=True, timeout=60.0) as resp:
        resp.raise_for_status()
        with zip_path.open("wb") as out_file:
            for chunk in resp.iter_bytes():
                out_file.write(chunk)

    with zipfile.ZipFile(zip_path, "r") as archive:
        archive.extractall(DATASET_ROOT)

    logger.info("Ekstraksi selesai di %s", ML_DIR)
    return ML_DIR


def parse_release_year(release_date: str, title: str) -> int | None:
    # Ekstrak tahun rilis valid (1888-2100) dari tanggal rilis atau judul film
    for candidate in (release_date[-4:] if len(release_date) >= 4 else "",):
        if candidate.isdigit():
            year = int(candidate)
            if 1888 <= year <= 2100:
                return year

    match = re.search(r"\((\d{4})\)", title)
    if match:
        year = int(match.group(1))
        if 1888 <= year <= 2100:
            return year
    return None


def import_movielens() -> None:
    # Import users, items, dan 100K ratings MovieLens ke MySQL secara idempotent dan cepat
    start_time = time.perf_counter()
    dataset_dir = ensure_dataset_downloaded()

    with SessionLocal() as db:
        existing_seed = db.scalar(
            select(User.user_id).where(User.email == "ml_user_1@movielens.local")
        )
        if existing_seed is not None:
            logger.info("Dataset MovieLens 100K sudah pernah diimpor. Proses dilewati.")
            return

        # 1. Import 943 users dengan satu hash Argon2id bersama agar proses seeding cepat
        shared_password_hash = hash_password("MovieLens123!")
        ml_user_objects: list[tuple[int, User]] = []
        with (dataset_dir / "u.user").open("r", encoding="latin-1") as user_file:
            for line in user_file:
                parts = line.strip().split("|")
                if not parts or not parts[0].isdigit():
                    continue
                ml_uid = int(parts[0])
                user = User(
                    username=f"ml_user_{ml_uid}",
                    email=f"ml_user_{ml_uid}@movielens.local",
                    password_hash=shared_password_hash,
                    role=UserRole.USER,
                )
                ml_user_objects.append((ml_uid, user))

        db.add_all([user for _, user in ml_user_objects])
        db.flush()
        user_id_map = {ml_uid: user.user_id for ml_uid, user in ml_user_objects}
        logger.info("Berhasil menyiapkan %d users MovieLens", len(user_id_map))

        # 2. Import 1.682 film beserta metadata genre dan tahun rilis
        ml_item_objects: list[tuple[int, Item]] = []
        with (dataset_dir / "u.item").open("r", encoding="latin-1") as item_file:
            for line in item_file:
                parts = line.strip().split("|")
                if len(parts) < 24 or not parts[0].isdigit():
                    continue
                ml_iid = int(parts[0])
                title = parts[1].strip()[:255]
                release_year = parse_release_year(parts[2].strip(), title)
                genres = [
                    GENRE_NAMES[idx]
                    for idx, flag in enumerate(parts[5:24])
                    if flag == "1"
                ]
                genre_str = "|".join(genres)[:150] if genres else "Unknown"
                imdb_url = parts[4].strip()
                description = f"MovieLens 100K entry. Reference: {imdb_url}" if imdb_url else None

                item = Item(
                    title=title,
                    genre=genre_str,
                    description=description,
                    release_year=release_year,
                )
                ml_item_objects.append((ml_iid, item))

        db.add_all([item for _, item in ml_item_objects])
        db.flush()
        item_id_map = {ml_iid: item.item_id for ml_iid, item in ml_item_objects}
        logger.info("Berhasil menyiapkan %d film MovieLens", len(item_id_map))

        # 3. Deduplikasi dan batch-insert 100.000 interaksi RATING
        latest_ratings: dict[tuple[int, int], tuple[float, int]] = {}
        with (dataset_dir / "u.data").open("r", encoding="latin-1") as data_file:
            for line in data_file:
                parts = line.strip().split("\t")
                if len(parts) < 4:
                    continue
                ml_uid, ml_iid, rating_val, ts = (
                    int(parts[0]),
                    int(parts[1]),
                    float(parts[2]),
                    int(parts[3]),
                )
                if ml_uid not in user_id_map or ml_iid not in item_id_map:
                    continue
                key = (user_id_map[ml_uid], item_id_map[ml_iid])
                if key not in latest_ratings or ts > latest_ratings[key][1]:
                    latest_ratings[key] = (rating_val, ts)

        rows_to_insert = [
            {
                "user_id": db_uid,
                "item_id": db_iid,
                "interaction_type": InteractionType.RATING,
                "rating": rating_val,
                "interacted_at": datetime.fromtimestamp(ts, tz=timezone.utc),
            }
            for (db_uid, db_iid), (rating_val, ts) in latest_ratings.items()
        ]

        chunk_size = 5000
        for start in range(0, len(rows_to_insert), chunk_size):
            db.execute(insert(Interaction), rows_to_insert[start : start + chunk_size])

        # 4. Sinkronkan avg_rating, rating_count, dan interaction_count untuk seluruh film
        db.execute(
            text(
                """
                UPDATE items i
                JOIN (
                    SELECT
                        item_id,
                        ROUND(COALESCE(AVG(CASE WHEN interaction_type = 'RATING' THEN rating END), 0.0), 4) AS avg_rating,
                        COALESCE(SUM(CASE WHEN interaction_type = 'RATING' THEN 1 ELSE 0 END), 0) AS rating_count,
                        COUNT(*) AS interaction_count
                    FROM interactions
                    GROUP BY item_id
                ) stats ON i.item_id = stats.item_id
                SET
                    i.avg_rating = stats.avg_rating,
                    i.rating_count = stats.rating_count,
                    i.interaction_count = stats.interaction_count
                """
            )
        )

        db.commit()
        elapsed = time.perf_counter() - start_time
        logger.info(
            "Import selesai: %d users, %d items, %d ratings dalam %.2f detik",
            len(user_id_map),
            len(item_id_map),
            len(rows_to_insert),
            elapsed,
        )


if __name__ == "__main__":
    import_movielens()