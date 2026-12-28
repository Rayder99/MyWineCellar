"""Anmeldung per Session-Cookie. Konten werden nur über die Kommandozeile verwaltet."""
import hashlib
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

import click
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .mail import MailError, send_mail

MIN_PASSWORD_LENGTH = 8
CONFIRM_MAX_AGE = 48 * 60 * 60
EMAIL = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+")
# Für unbekannte Namen wird trotzdem ein Hash geprüft, damit die Antwortzeit nichts verrät.
DUMMY_HASH = generate_password_hash("dummy")

bp = Blueprint("auth", __name__, cli_group=None)


def _fingerprint(password_hash):
    """Bindet die Session ans Passwort: Nach einer Änderung sind alte Sessions ungültig."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def _find_user(username):
    return get_db().execute("SELECT * FROM user WHERE username = ?", (username,)).fetchone()


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="confirm-email")


def send_confirmation(user):
    """Verschickt den signierten Bestätigungslink; True, wenn wirklich eine Mail rausging."""
    token = _serializer().dumps([user["id"], user["email"]])
    link = current_app.config["BASE_URL"].rstrip("/") + f"/confirm/{token}"
    body = (
        f"Hello {user['username']},\n\n"
        f"please confirm your email address for MyWineCellar:\n\n{link}\n\n"
        "The link is valid for 48 hours.\n"
    )
    return send_mail(user["email"], "Confirm your MyWineCellar email address", body)


def _may_log_in(user):
    return bool(user["confirmed_at"]) or not current_app.config["REQUIRE_EMAIL_CONFIRMATION"]


def log_in(user):
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["auth"] = _fingerprint(user["password_hash"])


@bp.before_app_request
def require_login():
    """Sperrt alles außer Login, Bestätigung und statischen Dateien, also auch neue Routen und Fotos."""
    g.user = None
    if request.endpoint == "static":
        return None
    if "user_id" in session:
        user = get_db().execute("SELECT * FROM user WHERE id = ?", (session["user_id"],)).fetchone()
        if user and _may_log_in(user) and session.get("auth") == _fingerprint(user["password_hash"]):
            g.user = user
        else:
            session.clear()
    if g.user or request.endpoint in ("auth.login", "auth.confirm"):
        return None
    target = request.full_path.rstrip("?") if request.method == "GET" else None
    return redirect(url_for("auth.login", next=target if target != "/" else None))


def _safe_target(target):
    """Nur Pfade dieser App, damit ?next= nicht auf fremde Seiten weiterleitet."""
    if (
        target
        and target.isprintable()
        and target.startswith("/")
        and not target.startswith("//")
        and "\\" not in target
        and not urlsplit(target).netloc
    ):
        return target
    return url_for("wines.index")


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("wines.index"))
    username, error, status, unconfirmed = "", None, 200, False
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = _find_user(username)
        valid = check_password_hash(
            user["password_hash"] if user else DUMMY_HASH, request.form.get("password", "")
        )
        if not (user and valid):
            error, status = "Wrong username or password.", 401
        elif _may_log_in(user):
            log_in(user)
            return redirect(_safe_target(request.args.get("next")))
        else:
            unconfirmed, status = True, 403
            if "resend" in request.form:
                error = _resend(user)
                status = 503 if error else 200
            else:
                error = "Please confirm your email address first."
    has_users = get_db().execute("SELECT 1 FROM user LIMIT 1").fetchone() is not None
    page = render_template(
        "login.html", username=username, error=error, has_users=has_users, unconfirmed=unconfirmed
    )
    return page, status


def _resend(user):
    """Gibt bei Erfolg None zurück, sonst die Fehlermeldung."""
    try:
        sent = send_confirmation(user)
    except MailError:
        current_app.logger.exception("Sending the confirmation mail failed")
        return "The email could not be sent. Please try again later."
    where = f"to {user['email']}" if sent else "in the server terminal"
    flash(f"Confirmation link sent {where}.", "success")
    return None


@bp.route("/confirm/<token>", methods=("GET", "POST"))
def confirm(token):
    """Bestätigt erst per POST, damit Link-Scanner in Postfächern nichts auslösen."""
    try:
        user_id, email = _serializer().loads(token, max_age=CONFIRM_MAX_AGE)
    except BadData:
        user_id = email = None
    user = get_db().execute("SELECT * FROM user WHERE id = ? AND email = ?", (user_id, email)).fetchone()
    if user is None:
        flash("This confirmation link is invalid or has expired.", "error")
    elif user["confirmed_at"]:
        flash("Your email address is already confirmed.", "success")
    elif request.method == "GET":
        return render_template("confirm.html", email=user["email"], username=user["username"])
    else:
        db = get_db()
        with db:
            db.execute("UPDATE user SET confirmed_at = ? WHERE id = ?", (_now(), user["id"]))
        flash("Email address confirmed. You can log in now.", "success")
    return redirect(url_for("auth.login"))


@bp.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))


def _hash_new_password(password):
    if len(password) < MIN_PASSWORD_LENGTH:
        raise click.ClickException(f"The password needs at least {MIN_PASSWORD_LENGTH} characters.")
    return generate_password_hash(password)


password_option = click.option(
    "--password", prompt=True, hide_input=True, confirmation_prompt=True,
    help="Asked for interactively if omitted.",
)


@bp.cli.command("create-user")
@click.argument("username")
@click.option("--email", prompt=True)
@password_option
def create_user(username, email, password):
    """Create a login account."""
    username, email = username.strip(), email.strip()
    if not username:
        raise click.ClickException("The username must not be empty.")
    if _find_user(username):
        raise click.ClickException(f"User {username} already exists.")
    if not EMAIL.fullmatch(email):
        raise click.ClickException(f"{email} is not a valid email address.")
    db = get_db()
    if db.execute("SELECT 1 FROM user WHERE email = ?", (email,)).fetchone():
        raise click.ClickException(f"The email address {email} is already in use.")
    password_hash = _hash_new_password(password)
    with db:
        db.execute(
            "INSERT INTO user (username, password_hash, email, created_at) VALUES (?, ?, ?, ?)",
            (username, password_hash, email, _now()),
        )
    click.echo(f"User {username} created.")
    if current_app.config["REQUIRE_EMAIL_CONFIRMATION"]:
        _send_from_cli(_find_user(username))


def _send_from_cli(user):
    try:
        if send_confirmation(user):
            click.echo(f"Confirmation link sent to {user['email']}.")
    except MailError as error:
        raise click.ClickException(
            f"The email could not be sent ({error}). Retry with: send-confirmation {user['username']}"
        ) from error


@bp.cli.command("send-confirmation")
@click.argument("username")
def resend_confirmation(username):
    """Send the confirmation link again."""
    user = _find_user(username)
    if not user:
        raise click.ClickException(f"User {username} does not exist.")
    if user["confirmed_at"]:
        raise click.ClickException(f"The email address of {username} is already confirmed.")
    _send_from_cli(user)


@bp.cli.command("set-password")
@click.argument("username")
@password_option
def set_password(username, password):
    """Change a password and end that user's sessions."""
    if not _find_user(username):
        raise click.ClickException(f"User {username} does not exist.")
    password_hash = _hash_new_password(password)
    db = get_db()
    with db:
        db.execute("UPDATE user SET password_hash = ? WHERE username = ?", (password_hash, username))
    click.echo(f"Password for {username} changed.")


@bp.cli.command("delete-user")
@click.argument("username")
def delete_user(username):
    """Delete a login account (wines are kept)."""
    db = get_db()
    with db:
        deleted = db.execute("DELETE FROM user WHERE username = ?", (username,)).rowcount
    if not deleted:
        raise click.ClickException(f"User {username} does not exist.")
    click.echo(f"User {username} deleted.")
