import pytest

from mywinecellar.db import get_db


@pytest.fixture
def make_user():
    """Legt über die Kommandozeile ein Konto an und bestätigt dessen Adresse direkt."""
    def make(app, username, password):
        result = app.test_cli_runner().invoke(
            args=["create-user", username, "--email", f"{username}@example.com", "--password", password]
        )
        assert result.exit_code == 0, result.output
        with app.app_context():
            db = get_db()
            with db:
                db.execute("UPDATE user SET confirmed_at = created_at WHERE username = ?", (username,))

    return make
