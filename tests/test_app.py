import io
import re
import sqlite3
from datetime import UTC, datetime

import pytest
from flask import session
from PIL import Image

from mywinecellar import create_app
from mywinecellar.auth import log_in
from mywinecellar.db import get_db
from mywinecellar.wines import format_price, parse_price, parse_rating, parse_vintage

WINE = {
    "name": "Grüner Veltliner Federspiel",
    "grape": "Grüner Veltliner",
    "origin": "Österreich, Wachau",
    "purchase_place": "Weinhandlung Huber",
    "price": "",
    "vintage": "",
    "rating": "",
}


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "WTF_CSRF_ENABLED": False,
        "DATABASE": str(tmp_path / "wines.db"),
    })


def test_wsgi_entrypoint_exports_application(tmp_path, monkeypatch):
    monkeypatch.setenv("MYWINECELLAR_DATABASE", str(tmp_path / "entrypoint.db"))
    monkeypatch.setenv("MYWINECELLAR_SECRET_KEY", "test")

    from app import app as wsgi_app

    assert wsgi_app.test_client().get("/").status_code == 302


@pytest.fixture
def client(app, make_user):
    """Legt die Session direkt an; der Login selbst wird in test_auth.py geprüft."""
    client = app.test_client()
    make_user(app, "tester", "test-password")
    with app.test_request_context():
        user = get_db().execute("SELECT * FROM user").fetchone()
        log_in(user)
        data = dict(session)
    with client.session_transaction() as stored_session:
        stored_session.update(data)
    return client


def stored(app):
    """IDs aller Fotos in der Datenbank."""
    with app.app_context():
        return [row["id"] for row in get_db().execute("SELECT id FROM photo")]


def image(fmt="JPEG", size=(400, 600), mode="RGB", **options):
    buffer = io.BytesIO()
    Image.new(mode, size).save(buffer, fmt, **options)
    buffer.seek(0)
    return buffer


def save(client, url="/wines/new", **fields):
    return client.post(url, data=WINE | fields, follow_redirects=True)


@pytest.mark.parametrize("text, cents", [
    ("", None), ("0", 0), ("12", 1200), ("12,5", 1250), ("12.50 €", 1250),
    ("1,234", 123400), ("1,234.50", 123450),
])
def test_parse_price(text, cents):
    assert parse_price(text) == cents


@pytest.mark.parametrize("text", ["abc", "-5", "12.345", "1.234,50", "1,2,3", "٣"])
def test_parse_price_rejects(text):
    with pytest.raises(ValueError):
        parse_price(text)


def test_format_price():
    assert format_price(123405) == "1,234.05"


def test_create_without_optional_fields(client):
    page = save(client).text
    assert WINE["name"] in page
    assert "No photo" in page
    assert ">Price</dt>" not in page and ">Rating</dt>" not in page


@pytest.mark.parametrize("field", ["name", "grape", "origin", "purchase_place"])
def test_required_fields(client, field):
    response = save(client, **{field: "  "})
    assert response.status_code == 422
    assert "is required." in response.text
    assert "No wines saved yet" in client.get("/").text


def test_edit(client):
    save(client, price="9.90")
    assert 'value="9.90"' in client.get("/wines/1/edit").text
    page = save(client, "/wines/1/edit", name="Neuer Name", price="").text
    assert "Neuer Name" in page and "9.90" not in page


def test_invalid_price_keeps_input(client):
    response = save(client, price="teuer")
    assert response.status_code == 422
    assert 'value="teuer"' in response.text and WINE["origin"] in response.text


@pytest.mark.parametrize("query, hit", [
    ("österreich", True), ("GRUNER", True), ("huber wachau", True), ("huber rioja", False), ("%", False),
])
def test_search(client, query, hit):
    save(client)
    assert (WINE["name"] in client.get("/", query_string={"q": query}).text) is hit


def test_photo_is_normalized(app, client):
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "Kamera"
    save(client, photo=(image(size=(4000, 2000), exif=exif), "etikett.jpg"))
    [photo_id] = stored(app)
    response = client.get(f"/photos/{photo_id}")
    assert response.mimetype == "image/jpeg"
    assert response.cache_control.private
    with Image.open(io.BytesIO(response.data)) as result:
        assert result.size == (800, 1600)
        assert not result.getexif()
    assert f"/photos/{photo_id}" in client.get("/").text


@pytest.mark.parametrize("fmt, mode", [("PNG", "RGBA"), ("PNG", "P"), ("PNG", "L"), ("WEBP", "RGB"), ("JPEG", "CMYK")])
def test_photo_formats(app, client, fmt, mode):
    assert save(client, photo=(image(fmt, mode=mode), "x")).status_code == 200
    assert len(stored(app)) == 1


def test_photo_replace_keep_remove(app, client):
    save(client, photo=(image(), "a.jpg"))
    first = stored(app)
    save(client, "/wines/1/edit")
    assert stored(app) == first
    save(client, "/wines/1/edit", photo=(image(), "b.jpg"))
    assert len(stored(app)) == 1 and stored(app) != first
    save(client, "/wines/1/edit", remove_photo="1")
    assert stored(app) == []


@pytest.mark.parametrize("payload", [b"kein Bild", image().getvalue()[:300], b""])
def test_invalid_photo(app, client, payload):
    assert save(client, photo=(io.BytesIO(payload), "x.jpg")).status_code == 422
    assert stored(app) == []


def test_photo_too_large(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 1000
    response = save(client, photo=(io.BytesIO(b"x" * 2000), "x.jpg"))
    assert "too large" in response.text


def test_delete_needs_confirmation(app, client):
    save(client, photo=(image(), "a.jpg"))
    assert "Delete “" in client.get("/wines/1/delete").text
    assert WINE["name"] in client.get("/").text
    client.post("/wines/1/delete")
    assert "No wines saved yet" in client.get("/").text
    assert stored(app) == []


def test_unknown_wine(client):
    assert client.get("/wines/99/edit").status_code == 404


def test_output_is_escaped(client):
    assert "<script>" not in save(client, name="<script>").text


def test_csrf(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    client.post("/wines/new", data=WINE)
    assert "No wines saved yet" in client.get("/").text
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/wines/new").text)[1]
    assert WINE["name"] in save(client, csrf_token=token).text


def test_vintage_and_rating(client):
    page = save(client, vintage="2019", rating="4").text
    assert "<dd>2019</dd>" in page and "4 of 5 stars" in page
    form = client.get("/wines/1/edit").text
    assert 'value="2019"' in form and 'value="4" checked' in form
    assert WINE["name"] in client.get("/", query_string={"q": "2019"}).text
    page = save(client, "/wines/1/edit").text
    assert "<dd>2019</dd>" not in page and "of 5 stars" not in page


@pytest.mark.parametrize("field, value", [("vintage", "19"), ("vintage", "3000"), ("rating", "6"), ("rating", "x")])
def test_invalid_vintage_and_rating(client, field, value):
    assert save(client, **{field: value}).status_code == 422


@pytest.mark.parametrize("parse", [parse_vintage, parse_rating])
def test_empty_is_optional(parse):
    assert parse("") is None


def test_records_who_added_and_when(app, client, make_user):
    before = datetime.now(UTC).replace(microsecond=0)
    page = save(client, added_by="someone else").text
    assert "Added by tester on <time" in page
    added_at = re.search(r'<time datetime="([^"]+)"', page)[1]
    assert before <= datetime.fromisoformat(added_at) <= datetime.now(UTC)

    # Bearbeiten durch andere und das Löschen des Kontos ändern die Angabe nicht.
    make_user(app, "other", "other-password")
    other = app.test_client()
    other.post("/login", data={"username": "other", "password": "other-password"})
    save(other, "/wines/1/edit", name="Renamed")
    app.test_cli_runner().invoke(args=["delete-user", "tester"])
    page = other.get("/").text
    assert "Renamed" in page and "Added by tester" in page and added_at in page


def test_unknown_photo(client):
    assert client.get("/photos/unknown").status_code == 404


def test_failed_save_leaves_no_photo(app, client):
    with app.app_context():
        get_db().execute(
            "CREATE TRIGGER fail BEFORE INSERT ON wine BEGIN SELECT RAISE(ABORT, 'no'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        save(client, photo=(image(), "a.jpg"))
    assert stored(app) == []
