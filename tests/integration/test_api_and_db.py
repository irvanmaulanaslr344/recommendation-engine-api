import pytest

from app.ml import model_manager as model_manager_module
from app.models.interaction import Interaction, InteractionType
from app.models.item import Item
from app.models.user import UserRole
from app.schemas.interaction import InteractionCreateRequest
from app.services.interaction_service import InteractionService


def test_auth_register_login_refresh_rotation_and_reuse_detection(client) -> None:
    # Uji alur registrasi, login, rotasi refresh token, hingga deteksi reuse attack
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "irvan_test",
            "email": "irvan@example.com",
            "password": "StrongPassword123!",
            "preferred_genre": "Sci-Fi",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["role"] == "USER"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "irvan@example.com", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    old_refresh = login.json()["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert rotated.status_code == 200
    new_refresh = rotated.json()["refresh_token"]
    assert new_refresh != old_refresh

    # Penggunaan ulang refresh token lama harus ditolak dan mencabut seluruh sesi aktif
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert reused.status_code == 401
    assert reused.json()["detail"]["code"] == "TOKEN_REUSE_DETECTED"

    # Token baru yang diterbitkan sebelumnya juga ikut tercabut
    revoked_new = client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert revoked_new.status_code == 401


def test_interactions_rating_uniqueness_view_history_and_stats_sync(client, create_user) -> None:
    # Verifikasi 1 rating aktif per user-item, banyak VIEW, dan sinkronisasi statistik item
    _, admin_headers = create_user("admin1", "admin1@example.com", role=UserRole.ADMIN)
    _, user_headers = create_user("user1", "user1@example.com", role=UserRole.USER)

    item_resp = client.post(
        "/api/v1/items",
        json={"title": "Inception", "genre": "Sci-Fi|Thriller", "release_year": 2010},
        headers=admin_headers,
    )
    assert item_resp.status_code == 201
    item_id = item_resp.json()["item_id"]

    # Tambah rating pertama
    r1 = client.post(
        "/api/v1/interactions",
        json={"item_id": item_id, "interaction_type": "RATING", "rating": 5.0},
        headers=user_headers,
    )
    assert r1.status_code == 201
    rating_id = r1.json()["interaction_id"]

    # Rating kedua untuk film yang sama wajib ditolak 409 Conflict
    r_dup = client.post(
        "/api/v1/interactions",
        json={"item_id": item_id, "interaction_type": "RATING", "rating": 4.0},
        headers=user_headers,
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["detail"]["code"] == "RATING_ALREADY_EXISTS"

    # VIEW berulang harus diizinkan
    for _ in range(2):
        v = client.post(
            "/api/v1/interactions",
            json={"item_id": item_id, "interaction_type": "VIEW"},
            headers=user_headers,
        )
        assert v.status_code == 201

    # Cek statistik agregat pada item
    detail = client.get(f"/api/v1/items/{item_id}")
    assert detail.status_code == 200
    assert detail.json()["avg_rating"] == 5.0
    assert detail.json()["rating_count"] == 1
    assert detail.json()["interaction_count"] == 3

    # Update rating dari 5 -> 3 dan pastikan cache ter-invalidasi
    upd = client.patch(
        f"/api/v1/interactions/{rating_id}",
        json={"rating": 3.0},
        headers=user_headers,
    )
    assert upd.status_code == 200
    detail_after = client.get(f"/api/v1/items/{item_id}")
    assert detail_after.json()["avg_rating"] == 3.0


def test_interaction_transaction_rollback_on_failure(db_session, create_user, monkeypatch) -> None:
    # Pastikan kegagalan di tengah transaksi melakukan rollback penuh (ACID Atomicity)
    user, _ = create_user("tx_user", "tx@example.com")
    item = Item(title="Interstellar", genre="Sci-Fi", release_year=2014)
    db_session.add(item)
    db_session.commit()
    db_session.refresh(item)

    service = InteractionService(db_session)

    def _boom(_item: Item) -> None:
        raise RuntimeError("Simulated DB sync failure")

    monkeypatch.setattr(service, "_sync_item_stats", _boom)

    with pytest.raises(RuntimeError):
        service.create_interaction(
            user=user,
            payload=InteractionCreateRequest(
                item_id=item.item_id,
                interaction_type=InteractionType.RATING,
                rating=5.0,
            ),
        )

    # Tidak boleh ada interaksi tersimpan akibat rollback
    remaining = db_session.query(Interaction).filter_by(user_id=user.user_id).count()
    db_session.refresh(item)
    assert remaining == 0
    assert item.interaction_count == 0


def test_redis_cache_hit_miss_and_etag_304(client, create_user) -> None:
    # Verifikasi Redis MISS -> HIT serta conditional request ETag -> 304 Not Modified
    _, admin_headers = create_user("cache_admin", "cadmin@example.com", role=UserRole.ADMIN)
    created = client.post(
        "/api/v1/items",
        json={"title": "The Matrix", "genre": "Sci-Fi|Action", "release_year": 1999},
        headers=admin_headers,
    )
    item_id = created.json()["item_id"]

    first = client.get(f"/api/v1/items/{item_id}")
    assert first.status_code == 200
    assert first.headers["x-cache"] == "MISS"
    etag = first.headers["etag"]

    second = client.get(f"/api/v1/items/{item_id}")
    assert second.status_code == 200
    assert second.headers["x-cache"] == "HIT"

    not_modified = client.get(f"/api/v1/items/{item_id}", headers={"If-None-Match": etag})
    assert not_modified.status_code == 304


def test_failed_retrain_preserves_active_model(client, create_user, monkeypatch) -> None:
    # Kegagalan training baru tidak boleh menonaktifkan model versi sebelumnya yang masih sehat
    _, admin_headers = create_user("ml_admin", "mladmin@example.com", role=UserRole.ADMIN)
    _, u1_headers = create_user("u1", "u1@example.com")
    _, u2_headers = create_user("u2", "u2@example.com")

    item_ids = []
    for title in ("Movie A", "Movie B", "Movie C"):
        resp = client.post(
            "/api/v1/items",
            json={"title": title, "genre": "Action", "release_year": 2020},
            headers=admin_headers,
        )
        item_ids.append(resp.json()["item_id"])

    for hdrs in (u1_headers, u2_headers):
        for iid in item_ids[:2]:
            client.post(
                "/api/v1/interactions",
                json={"item_id": iid, "interaction_type": "RATING", "rating": 5.0},
                headers=hdrs,
            )

    # Training pertama berhasil -> model_v1 aktif
    first_train = client.post("/api/v1/admin/model/retrain", headers=admin_headers)
    assert first_train.status_code == 200
    assert first_train.json()["model_version"] == "model_v1"

    # Simulasikan kegagalan pada training kedua
    monkeypatch.setattr(
        model_manager_module,
        "compute_top_k_similarities",
        lambda *_args, **_kwargs: [],
    )
    failed_train = client.post("/api/v1/admin/model/retrain", headers=admin_headers)
    assert failed_train.status_code == 400
    assert failed_train.json()["detail"]["code"] == "MODEL_TRAINING_FAILED"

    # Pastikan model_v1 tetap aktif melayani sistem
    status_resp = client.get("/api/v1/admin/model/status", headers=admin_headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["active_model"]["model_version"] == "model_v1"
    assert status_resp.json()["latest_run"]["status"] == "FAILED"