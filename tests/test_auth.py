import re

import pytest

from mywinecellar import create_app
from mywinecellar.db import get_db

PASSWORD = "correct horse"


@pytest.fixture
def app(tmp_path, make_user):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "wines.db"),
    })
    make_user(app, "Asia", PASSWORD)
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, username="Asia", password=PASSWORD, query=""):
    return client.post(f"/login{query}", data={"username": username, "password": password})


@pytest.mark.parametrize("method, url", [
    ("get", "/"), ("get", "/wines/new"), ("post", "/wines/new"), ("get", "/wines/1/edit"),
    ("post", "/wines/1/delete"), ("get", "/photos/x.jpg"), ("get", "/unknown"), ("post", "/logout"),
])
def test_everything_needs_login(client, method, url):
    response = getattr(client, method)(url)
    assert response.status_code == 302
    assert response.location.startswith("/login")


def test_login_page_and_static_are_public(client):
    assert client.get("/login").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_login_and_logout(client):
    assert login(client, username=" asia ").location == "/"
    assert "Log out" in client.get("/").text
    client.post("/logout")
    assert client.get("/").status_code == 302


@pytest.mark.parametrize("username, password", [("Asia", "wrong"), ("Nobody", PASSWORD), ("", "")])
def test_wrong_credentials(client, username, password):
    response = login(client, username, password)
    assert response.status_code == 401
    assert "Wrong username or password." in response.text
    assert client.get("/").status_code == 302


def test_returns_to_requested_page(client):
    assert client.get("/?q=rioja").location == "/login?next=/?q%3Drioja"
    assert login(client, query="?next=/wines/new").location == "/wines/new"


@pytest.mark.parametrize("target", [
    "https://evil.example", "//evil.example", "/%5Cevil.example", "/%09/evil.example", "javascript:alert(1)",
])
def test_no_open_redirect(client, target):
    assert login(client, query=f"?next={target}").location == "/"


def test_password_is_hashed(app):
    with app.app_context():
        [stored] = get_db().execute("SELECT password_hash FROM user").fetchone()
    assert PASSWORD not in stored


@pytest.mark.parametrize("command", [
    ["set-password", "Asia", "--password", "another password"],
    ["delete-user", "Asia"],
])
def test_account_changes_end_sessions(app, client, command):
    login(client)
    assert app.test_cli_runner().invoke(args=command).exit_code == 0
    assert client.get("/").status_code == 302


@pytest.mark.parametrize("command", [
    ["create-user", "asia", "--email", "new@example.com", "--password", PASSWORD],
    ["create-user", "Sven", "--email", "ASIA@example.com", "--password", PASSWORD],
    ["create-user", "Sven", "--email", "no-address", "--password", PASSWORD],
    ["create-user", "Sven", "--email", "sven@example.com", "--password", "short"],
    ["create-user", " ", "--email", "sven@example.com", "--password", PASSWORD],
    ["send-confirmation", "Asia"],
    ["send-confirmation", "Nobody"],
    ["set-password", "Nobody", "--password", PASSWORD],
    ["delete-user", "Nobody"],
])
def test_rejected_commands(app, command):
    assert app.test_cli_runner().invoke(args=command).exit_code == 1


def test_login_needs_csrf_token(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    login(client)
    assert client.get("/").status_code == 302
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text)[1]
    client.post("/login", data={"username": "Asia", "password": PASSWORD, "csrf_token": token})
    assert client.get("/").status_code == 200


def register(app, name="Sven"):
    """Neues, unbestätigtes Konto; gibt den Pfad aus dem Bestätigungslink zurück."""
    app.config["REQUIRE_EMAIL_CONFIRMATION"] = True
    result = app.test_cli_runner().invoke(
        args=["create-user", name, "--email", f"{name}@example.com", "--password", PASSWORD]
    )
    assert result.exit_code == 0, result.output
    return re.search(r"http://127\.0\.0\.1:5000(/confirm/\S+)", result.output)[1]


def user_row(app, name="Sven"):
    with app.app_context():
        return dict(get_db().execute("SELECT * FROM user WHERE username = ?", (name,)).fetchone())


def test_login_requires_confirmation(app, client):
    link = register(app)
    created = user_row(app)
    assert created["email"] == "Sven@example.com" and created["created_at"] and not created["confirmed_at"]

    response = login(client, "Sven")
    assert response.status_code == 403
    assert "Resend confirmation email" in response.text
    assert client.get("/").status_code == 302

    assert "Sven@example.com" in client.get(link).text
    assert not user_row(app)["confirmed_at"]
    client.post(link)
    assert user_row(app)["confirmed_at"]
    assert login(client, "Sven").location == "/"


def test_unconfirmed_hint_needs_password(app, client):
    register(app)
    assert "Resend" not in login(client, "Sven", "wrong").text


def test_resend_from_login_page(app, client, capsys):
    register(app)
    response = client.post("/login", data={"username": "Sven", "password": PASSWORD, "resend": "1"})
    assert response.status_code == 200
    assert "in the server terminal" in response.text
    assert "/confirm/" in capsys.readouterr().out


@pytest.mark.parametrize("tamper", [lambda link: link[:-3], lambda link: "/confirm/nonsense"])
def test_invalid_link(app, client, tamper):
    link = tamper(register(app))
    assert client.post(link).location == "/login"
    assert not user_row(app)["confirmed_at"]


def test_expired_link(app, client, monkeypatch):
    link = register(app)
    monkeypatch.setattr("mywinecellar.auth.CONFIRM_MAX_AGE", -1)
    client.post(link)
    assert not user_row(app)["confirmed_at"]


def test_link_of_deleted_user_does_not_confirm_successor(app, client):
    link = register(app)
    app.test_cli_runner().invoke(args=["delete-user", "Sven"])
    register(app)
    client.post(link)
    assert not user_row(app)["confirmed_at"]


class FakeSMTP:
    sent = []

    def __init__(self, server, port, timeout):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context):
        self.calls.append("tls")

    def login(self, username, password):
        self.calls.append("login")

    def send_message(self, message):
        self.sent.append((self.calls, message))


def test_mail_is_sent_encrypted(app, monkeypatch):
    app.config.update(REQUIRE_EMAIL_CONFIRMATION=True, MAIL_SERVER="smtp.example.com", MAIL_USERNAME="bot@example.com", MAIL_PASSWORD="x")
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    result = app.test_cli_runner().invoke(
        args=["create-user", "Sven", "--email", "sven@example.com", "--password", PASSWORD]
    )
    assert "sent to sven@example.com" in result.output and "/confirm/" not in result.output
    [(calls, message)] = FakeSMTP.sent
    assert calls == ["tls", "login"]
    assert message["To"] == "sven@example.com" and "/confirm/" in message.get_content()


def test_mail_failure_is_reported(app, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError("connection refused")

    app.config.update(REQUIRE_EMAIL_CONFIRMATION=True, MAIL_SERVER="smtp.example.com")
    monkeypatch.setattr("smtplib.SMTP", refuse)
    result = app.test_cli_runner().invoke(
        args=["create-user", "Sven", "--email", "sven@example.com", "--password", PASSWORD]
    )
    assert result.exit_code == 1 and "send-confirmation Sven" in result.output
    assert user_row(app)


def test_confirmation_is_off_by_default(app, client):
    result = app.test_cli_runner().invoke(
        args=["create-user", "Sven", "--email", "sven@example.com", "--password", PASSWORD]
    )
    assert result.exit_code == 0 and "/confirm/" not in result.output
    assert login(client, "Sven").location == "/"
    assert client.get("/").status_code == 200
