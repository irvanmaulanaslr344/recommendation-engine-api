from app.models.user import UserRole


def test_security_headers_present_on_api_response(client) -> None:
    # Pastikan seluruh HTTP security headers terpasang pada response API
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "max-age=" in resp.headers["strict-transport-security"]
    assert "default-src 'none'" in resp.headers["content-security-policy"]
    assert "x-request-id" in resp.headers


def test_rbac_blocks_regular_user_from_admin_endpoints(client, create_user) -> None:
    # Pengujian OWASP Broken Function Level Authorization (BFLA)
    _, user_headers = create_user("normal_user", "normal@example.com", role=UserRole.USER)

    assert client.get("/api/v1/admin/users", headers=user_headers).status_code == 403
    assert client.post("/api/v1/admin/model/retrain", headers=user_headers).status_code == 403
    assert client.get("/api/v1/admin/statistics", headers=user_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/items",
            json={"title": "Blocked Movie", "genre": "Drama", "release_year": 2022},
            headers=user_headers,
        ).status_code
        == 403
    )


def test_bola_blocks_modifying_other_users_interaction(client, create_user) -> None:
    # Pengujian OWASP Broken Object Level Authorization (BOLA)
    _, admin_headers = create_user("sec_admin", "secadmin@example.com", role=UserRole.ADMIN)
    _, owner_headers = create_user("owner", "owner@example.com", role=UserRole.USER)
    _, attacker_headers = create_user("attacker", "attacker@example.com", role=UserRole.USER)

    item_id = client.post(
        "/api/v1/items",
        json={"title": "Target Movie", "genre": "Action", "release_year": 2021},
        headers=admin_headers,
    ).json()["item_id"]

    interaction_id = client.post(
        "/api/v1/interactions",
        json={"item_id": item_id, "interaction_type": "RATING", "rating": 5.0},
        headers=owner_headers,
    ).json()["interaction_id"]

    # User lain tidak boleh mengubah atau menghapus interaksi milik owner
    patch_resp = client.patch(
        f"/api/v1/interactions/{interaction_id}",
        json={"rating": 1.0},
        headers=attacker_headers,
    )
    delete_resp = client.delete(
        f"/api/v1/interactions/{interaction_id}",
        headers=attacker_headers,
    )
    assert patch_resp.status_code == 403
    assert delete_resp.status_code == 403


def test_invalid_bearer_token_returns_401(client) -> None:
    # Token rusak atau palsu wajib ditolak 401 Unauthorized
    resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "INVALID_TOKEN"


def test_login_rate_limiting_blocks_brute_force(client, create_user) -> None:
    # Percobaan login gagal melebihi batas (5x/menit) harus diblokir 429 Too Many Requests
    create_user("victim", "victim@example.com", password="RealPassword123!")

    for _ in range(5):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "victim@example.com", "password": "WrongPassword!"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "victim@example.com", "password": "WrongPassword!"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "TOO_MANY_REQUESTS"


def test_request_size_limit_rejects_oversized_payload(client) -> None:
    # Payload > 1 MB wajib ditolak 413 Payload Too Large (Unrestricted Resource Consumption)
    oversized_body = "x" * 1_100_000
    resp = client.post(
        "/api/v1/auth/login",
        content=oversized_body,
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 413
    assert resp.json()["detail"]["code"] == "PAYLOAD_TOO_LARGE"