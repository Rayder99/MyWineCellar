import re
from datetime import UTC, date, datetime

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from .db import fold, get_db
from .photos import InvalidPhoto, delete_photo, load_photo, process_photo, store_photo

bp = Blueprint("wines", __name__)

REQUIRED = {
    "name": "Wine name",
    "grape": "Grape variety",
    "origin": "Origin",
    "purchase_place": "Purchase place",
}
MAX_LENGTH = 200
MIN_VINTAGE = 1900
# 12 | 12.5 | 12,50 | 1,234 | 1,234.50
PRICE = re.compile(
    r"(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?)|(\d{1,7})(?:[,.](\d{1,2}))?", re.ASCII
)


def parse_price(text):
    """Preiseingabe in Cent; None bei leerem Feld, sonst ValueError."""
    text = text.replace("€", "").strip()
    if not text:
        return None
    match = PRICE.fullmatch(text)
    if not match:
        raise ValueError(text)
    grouped, euros, cents = match.groups()
    if grouped:
        euros, _, cents = grouped.replace(",", "").partition(".")
    return int(euros) * 100 + int((cents or "").ljust(2, "0"))


def format_price(cents):
    euros, rest = divmod(cents, 100)
    return f"{euros:,}.{rest:02d}"


def format_timestamp(value):
    """Gespeicherte UTC-Zeit in der Ortszeit des Servers, z. B. 28 Dec 2026, 14:05."""
    local = datetime.fromisoformat(value).astimezone()
    return f"{local.day} {local:%b %Y, %H:%M}"


def parse_vintage(text):
    """Jahrgang als Zahl; None bei leerem Feld, sonst ValueError."""
    if not text:
        return None
    if not re.fullmatch(r"\d{4}", text, re.ASCII) or not MIN_VINTAGE <= int(text) <= date.today().year:
        raise ValueError(text)
    return int(text)


def parse_rating(text):
    """1 bis 5 Sterne; None ohne Bewertung, sonst ValueError."""
    if not text:
        return None
    if text not in ("1", "2", "3", "4", "5"):
        raise ValueError(text)
    return int(text)


@bp.get("/")
def index():
    query = request.args.get("q", "").strip()
    sql = "SELECT * FROM wine"
    terms = fold(query).split()
    if terms:
        haystack = (
            "fold(name || ' ' || grape || ' ' || origin || ' ' || purchase_place"
            " || ' ' || coalesce(vintage, ''))"
        )
        sql += " WHERE " + " AND ".join([f"instr({haystack}, ?) > 0"] * len(terms))
    wines = get_db().execute(sql + " ORDER BY fold(name), id", terms).fetchall()
    return render_template("index.html", wines=wines, query=query)


@bp.route("/wines/new", methods=("GET", "POST"))
def create():
    return _edit_form(None)


@bp.route("/wines/<int:wine_id>/edit", methods=("GET", "POST"))
def edit(wine_id):
    return _edit_form(_get_wine(wine_id))


@bp.route("/wines/<int:wine_id>/delete", methods=("GET", "POST"))
def delete(wine_id):
    wine = _get_wine(wine_id)
    if request.method == "GET":
        return render_template("delete.html", wine=wine)
    db = get_db()
    with db:
        db.execute("DELETE FROM wine WHERE id = ?", (wine_id,))
        delete_photo(wine["photo"])
    flash(f"“{wine['name']}” was deleted.", "success")
    return redirect(url_for("wines.index"))


@bp.get("/photos/<photo_id>")
def photo(photo_id):
    data = load_photo(photo_id)
    if data is None:
        abort(404)
    response = Response(data, mimetype="image/jpeg")
    response.cache_control.private = True
    response.cache_control.max_age = 31536000
    return response


def _get_wine(wine_id):
    wine = get_db().execute("SELECT * FROM wine WHERE id = ?", (wine_id,)).fetchone()
    if wine is None:
        abort(404)
    return wine


def _edit_form(wine):
    if request.method == "GET":
        values = {field: wine[field] if wine else "" for field in REQUIRED}
        has_price = wine and wine["price_cents"] is not None
        values["price"] = format_price(wine["price_cents"]) if has_price else ""
        for field in ("vintage", "rating"):
            values[field] = str(wine[field] or "") if wine else ""
        return render_template("form.html", wine=wine, values=values, errors={})

    values = {field: request.form.get(field, "").strip() for field in (*REQUIRED, "price", "vintage", "rating")}
    errors = {}
    for field, label in REQUIRED.items():
        if not values[field]:
            errors[field] = f"{label} is required."
        elif len(values[field]) > MAX_LENGTH:
            errors[field] = f"{MAX_LENGTH} characters maximum."
    price_cents = None
    try:
        price_cents = parse_price(values["price"])
    except ValueError:
        errors["price"] = "Please enter an amount like 12.50."
    vintage = rating = None
    try:
        vintage = parse_vintage(values["vintage"])
    except ValueError:
        errors["vintage"] = f"Year from {MIN_VINTAGE} to {date.today().year}."
    try:
        rating = parse_rating(values["rating"])
    except ValueError:
        errors["rating"] = "Please choose 1 to 5 stars."

    upload = request.files.get("photo")
    has_upload = bool(upload and upload.filename)
    new_photo = None
    if has_upload and not errors:
        try:
            new_photo = process_photo(upload)
        except InvalidPhoto:
            errors["photo"] = "Please choose a JPEG, PNG or WebP file."
    elif has_upload:
        errors["photo"] = "Please select the photo again."
    if errors:
        return render_template("form.html", wine=wine, values=values, errors=errors), 422

    old_photo = wine["photo"] if wine else None
    db = get_db()
    with db:
        if new_photo:
            photo_id = store_photo(new_photo)
        else:
            photo_id = None if request.form.get("remove_photo") else old_photo
        row = (*(values[field] for field in REQUIRED), price_cents, photo_id, vintage, rating)
        if wine:
            db.execute(
                "UPDATE wine SET name = ?, grape = ?, origin = ?, purchase_place = ?,"
                " price_cents = ?, photo = ?, vintage = ?, rating = ? WHERE id = ?",
                (*row, wine["id"]),
            )
        else:
            db.execute(
                "INSERT INTO wine"
                " (name, grape, origin, purchase_place, price_cents, photo, vintage, rating,"
                " added_by, added_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*row, g.user["username"], datetime.now(UTC).isoformat(timespec="seconds")),
            )
        if old_photo != photo_id:
            delete_photo(old_photo)
    flash(f"“{values['name']}” was saved.", "success")
    return redirect(url_for("wines.index"))
