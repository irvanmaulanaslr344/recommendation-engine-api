from app.models.user import UserRole


def test_end_to_end_recommendation_journey(client, create_user) -> None:
    # Skenario fungsional penuh: seed film -> cold start -> interaksi -> retrain -> rekomendasi CF
    _, admin_headers = create_user("e2e_admin", "e2e_admin@example.com", role=UserRole.ADMIN)
    _, peer_a_headers = create_user("peer_a", "peera@example.com")
    _, peer_b_headers = create_user("peer_b", "peerb@example.com")

    movies = [
        {"title": "Sci-Fi One", "genre": "Sci-Fi|Action", "release_year": 2015},
        {"title": "Sci-Fi Two", "genre": "Sci-Fi|Adventure", "release_year": 2017},
        {"title": "Drama One", "genre": "Drama", "release_year": 2019},
    ]
    item_ids = [
        client.post("/api/v1/items", json=m, headers=admin_headers).json()["item_id"]
        for m in movies
    ]
    scifi_1, scifi_2, drama_1 = item_ids

    # Peer A dan Peer B sama-sama menyukai Sci-Fi One dan Sci-Fi Two
    for hdrs in (peer_a_headers, peer_b_headers):
        client.post(
            "/api/v1/interactions",
            json={"item_id": scifi_1, "interaction_type": "RATING", "rating": 5.0},
            headers=hdrs,
        )
        client.post(
            "/api/v1/interactions",
            json={"item_id": scifi_2, "interaction_type": "RATING", "rating": 5.0},
            headers=hdrs,
        )

    # 1. User baru mendaftar dengan preferensi genre Sci-Fi
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "new_viewer",
            "email": "viewer@example.com",
            "password": "ViewerPassword123!",
            "preferred_genre": "Sci-Fi",
        },
    )
    assert reg.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@example.com", "password": "ViewerPassword123!"},
    )
    viewer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 2. Cold start: user baru belum punya interaksi, tetap mendapat rekomendasi berbasis genre
    cold_rec = client.get("/api/v1/recommendations/me?n=5", headers=viewer_headers)
    assert cold_rec.status_code == 200
    assert cold_rec.json()["strategy"] == "cold_start_genre"
    assert cold_rec.json()["total"] > 0
    assert "private" in cold_rec.headers["cache-control"]

    # 3. User baru memberi rating bintang 5 pada Sci-Fi One
    rate = client.post(
        "/api/v1/interactions",
        json={"item_id": scifi_1, "interaction_type": "RATING", "rating": 5.0},
        headers=viewer_headers,
    )
    assert rate.status_code == 201

    # 4. Admin menjalankan model retraining
    retrain = client.post("/api/v1/admin/model/retrain", headers=admin_headers)
    assert retrain.status_code == 200
    assert retrain.json()["status"] == "SUCCESS"

    # 5. User meminta rekomendasi -> sistem menyarankan Sci-Fi Two dan tidak menyertakan Sci-Fi One
    cf_rec = client.get("/api/v1/recommendations/me?n=5", headers=viewer_headers)
    assert cf_rec.status_code == 200
    body = cf_rec.json()
    assert body["strategy"] == "collaborative_filtering"
    rec_ids = [item["item_id"] for item in body["recommendations"]]
    assert scifi_2 in rec_ids
    assert scifi_1 not in rec_ids
    assert len(rec_ids) == len(set(rec_ids))  

    # 6. Endpoint similar items mengembalikan Sci-Fi Two untuk sumber Sci-Fi One
    similar = client.get(f"/api/v1/similar/{scifi_1}?n=5")
    assert similar.status_code == 200
    similar_ids = [item["item_id"] for item in similar.json()["similar_items"]]
    assert scifi_2 in similar_ids
    assert scifi_1 not in similar_ids
    assert drama_1 not in similar_ids