from fastapi.testclient import TestClient

from app.access import hash_password, verify_password
from app.main import app


def test_pbkdf2_password_hashing() -> None:
    hashed = hash_password("StrongPass123!")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass123!", hashed) is False
    assert verify_password("anything", None) is False


def test_bootstrap_login_admin_user_creation_and_logout(isolated: None) -> None:
    with TestClient(app) as client:
        st0 = client.get("/api/v1/auth/status")
        assert st0.status_code == 200
        assert st0.json()["has_users"] is False

        # First-run bootstrap creates initial admin
        boot = client.post(
            "/api/v1/auth/bootstrap",
            json={"username": "alice", "password": "AdminPassword123"},
        )
        assert boot.status_code == 201
        admin_token = boot.json()["access_token"]
        assert boot.json()["user"]["role"] == "admin"

        # Subsequent bootstrap must be rejected
        boot_again = client.post(
            "/api/v1/auth/bootstrap",
            json={"username": "attacker", "password": "AdminPassword123"},
        )
        assert boot_again.status_code == 403

        st1 = client.get("/api/v1/auth/status")
        assert st1.json()["has_users"] is True

        # Wrong password rejected
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "WrongPassword"},
        )
        assert bad_login.status_code == 401

        # Valid login issues working token
        good_login = client.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "AdminPassword123"},
        )
        assert good_login.status_code == 200
        fresh_token = good_login.json()["access_token"]
        assert fresh_token != admin_token
        admin_h = {"Authorization": f"Bearer {fresh_token}"}

        # Admin creates sales user
        create_sales = client.post(
            "/api/v1/admin/users",
            json={"username": "bob", "password": "SalesPassword123", "role": "sales"},
            headers=admin_h,
        )
        assert create_sales.status_code == 201

        sales_login = client.post(
            "/api/v1/auth/login",
            json={"username": "bob", "password": "SalesPassword123"},
        )
        assert sales_login.status_code == 200
        sales_h = {"Authorization": f"Bearer {sales_login.json()['access_token']}"}
        assert (
            client.post(
                "/api/v1/admin/users",
                json={"username": "carol", "password": "Password123", "role": "sales"},
                headers=sales_h,
            ).status_code
            == 403
        )

        # Logout revokes current token
        assert client.post("/api/v1/auth/logout", headers=admin_h).status_code == 200
        assert client.get("/api/v1/auth/me", headers=admin_h).status_code == 401
