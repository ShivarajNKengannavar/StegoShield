"""Account rules, checked through the API.

Run from the backend folder:  python -m pytest test_auth.py
"""
import sys

import pytest

import app as stego_app
import auth_utils
import create_admin

USER = {"email": "user@example.com", "password": "a-test-password"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_utils, "USERS_FILE", str(tmp_path / "users.json"))
    return stego_app.app.test_client()


def admin_page(client, account):
    login = client.post("/api/auth/login", json=account)
    assert login.status_code == 200, login.json
    return client.get(
        "/api/auth/admin", headers={"Authorization": f"Bearer {login.json['token']}"}
    ).status_code


def test_signup_cannot_ask_for_admin(client):
    reply = client.post("/api/auth/signup", json={**USER, "role": "admin"})
    assert reply.status_code == 201
    assert auth_utils.find_user(USER["email"])["role"] == "user"
    assert admin_page(client, USER) == 403


def test_create_admin_command_makes_an_admin(client, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["create_admin.py", USER["email"]])
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt: USER["password"])
    create_admin.main()
    assert admin_page(client, USER) == 200


def test_forgot_gives_nothing_away(client):
    client.post("/api/auth/signup", json=USER)
    known = client.post("/api/auth/forgot", json={"email": USER["email"]})
    unknown = client.post("/api/auth/forgot", json={"email": "nobody@example.com"})
    assert "reset_token" not in known.json
    assert (known.status_code, known.json) == (unknown.status_code, unknown.json)
