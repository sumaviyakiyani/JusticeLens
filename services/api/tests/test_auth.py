def test_health_reports_pgvector(client):
    j = client.get("/api/health").json()
    assert j["database"] and j["pgvector"]


def test_register_login_me(client):
    body = {"email": "Zed@Example.com", "password": "correct-horse-battery"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    assert client.post("/api/auth/register", json=body).status_code == 409
    t = client.post("/api/auth/login", json=body).json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).json()
    assert me["email"] == "zed@example.com" and me["ai_consent"] is False


def test_bad_credentials_and_weak_password(client):
    assert client.post("/api/auth/login", json={"email": "no@example.com", "password": "x" * 12}).status_code == 401
    assert client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"}).status_code == 422


def test_password_over_bcrypt_byte_limit_is_rejected(client):
    for password in ("a" * 73, "é" * 37):
        response = client.post(
            "/api/auth/register",
            json={"email": "long-password@example.com", "password": password},
        )
        assert response.status_code == 422
        assert "72 UTF-8 bytes" in response.json()["detail"][0]["msg"]


def test_protected_routes_need_a_valid_token(client):
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_consent_toggle(client, alice):
    assert client.put("/api/auth/consent", json={"ai_consent": True}, headers=alice).json()["ai_consent"] is True
