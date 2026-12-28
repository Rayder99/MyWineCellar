import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, flash, redirect, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

from . import auth, db, wines

csrf = CSRFProtect()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    instance = Path(app.instance_path)
    app.config.from_mapping(
        DATABASE=str(Path(app.root_path).parent / "wines.db"),
        MAX_CONTENT_LENGTH=15 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        # Basis für Links in Mails; bewusst nicht aus dem Host-Header der Anfrage.
        BASE_URL="http://127.0.0.1:5000",
        REQUIRE_EMAIL_CONFIRMATION=False,
        MAIL_SERVER=None,
        MAIL_PORT=587,
        MAIL_USERNAME=None,
        MAIL_PASSWORD=None,
        MAIL_FROM=None,
    )
    if test_config:
        app.config.from_mapping(test_config)
    else:
        # z. B. MYWINECELLAR_MAIL_SERVER; Tests sollen davon unberührt bleiben.
        app.config.from_prefixed_env("MYWINECELLAR")
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = _load_secret_key(instance)

    csrf.init_app(app)
    db.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(wines.bp)
    app.add_template_filter(wines.format_price, "price")
    app.add_template_filter(wines.format_timestamp, "timestamp")

    @app.errorhandler(413)
    def too_large(_error):
        flash("The photo is too large (15 MB maximum).", "error")
        return redirect(request.path if request.url_rule else url_for("wines.index"))

    @app.errorhandler(CSRFError)
    def csrf_failed(_error):
        flash("The form has expired. Please submit it again.", "error")
        return redirect(url_for("wines.index"))

    return app


def _load_secret_key(instance):
    instance.mkdir(parents=True, exist_ok=True)
    path = instance / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="ascii")
    return path.read_text(encoding="ascii").strip()
