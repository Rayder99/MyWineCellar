# MyWineCellar

Flask-App zum Verwalten von Lieblingsweinen (SQLite, inklusive Etikettenfotos). Oberfläche auf Englisch.

## Start (Windows, PowerShell)

`app.py` ist der gemeinsame Einstiegspunkt. Die App kann mit den Batch-Dateien
im Projektordner gestartet werden:

- `start.bat` startet sie mit Waitress.
- `start-debug.bat` startet sie mit dem Flask-Entwicklungsserver im Debug-Modus.

Beide aktivieren zuerst die vorhandene `.venv`-Umgebung. Falls sie noch fehlt:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Alternativ direkt starten:

```powershell
.\.venv\Scripts\python app.py
.\.venv\Scripts\python app.py --debug
```

Waitress und der Flask-Entwicklungsserver lauschen standardmäßig nur auf `127.0.0.1:5000`.
Auf Linux/macOS kann man die Umgebung mit `python3 -m venv .venv` anlegen und
anschließend `.venv/bin/python app.py` starten.
Danach http://127.0.0.1:5000 öffnen. Die Datenbank wird beim ersten Start angelegt.

## Ubuntu mit Gunicorn

Gunicorn importiert dieselbe Flask-Anwendung aus `app.py`; die Datei startet dabei
keinen eigenen Server:

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install gunicorn
.venv/bin/gunicorn --bind 127.0.0.1:8000 app:app
```

Der Gunicorn-Befehl kann als `ExecStart` in einem systemd-Dienst verwendet werden.
Ein vorgeschalteter Webserver oder Plesk-Reverse-Proxy kann auf `127.0.0.1:8000` weiterleiten.

## Daten

Weine, Fotos und Konten liegen in `wines.db` im Hauptverzeichnis. Für ein Backup diese Datei kopieren (bei beendeter App).
`instance/secret_key` signiert die Anmelde-Cookies; geht er verloren, müssen sich alle neu anmelden.

Fotos: JPEG, PNG oder WebP bis 15 MB. Sie werden auf max. 1600 px verkleinert, als JPEG gespeichert und
verlieren dabei ihre EXIF-Daten (inkl. GPS).

## Benutzer

Alle Seiten und Fotos erfordern eine Anmeldung. Alle Benutzer teilen sich denselben Weinkeller;
jede Weinkarte zeigt, wer den Wein wann eingetragen hat.
Konten werden nur im Terminal verwaltet (Passwort mindestens 8 Zeichen, wird abgefragt und nur als Hash gespeichert):

```powershell
.\.venv\Scripts\python -m flask --app app create-user NAME
.\.venv\Scripts\python -m flask --app app send-confirmation NAME
.\.venv\Scripts\python -m flask --app app set-password NAME
.\.venv\Scripts\python -m flask --app app delete-user NAME
```

Die Anmeldung gilt 30 Tage. Die App ist für den lokalen Betrieb gedacht: Vor einem Betrieb im Netz braucht es
HTTPS, `SESSION_COOKIE_SECURE=True` und eine Begrenzung der Login-Versuche.

## E-Mail-Bestätigung

Die Bestätigung ist derzeit **abgeschaltet**; `create-user` speichert die Adresse nur. Ist sie eingeschaltet, kann man
sich erst nach Klick auf den zugeschickten Link anmelden (48 Stunden gültig). Dafür vor dem Start setzen:

```powershell
$env:MYWINECELLAR_REQUIRE_EMAIL_CONFIRMATION = "true"
$env:MYWINECELLAR_MAIL_SERVER = "smtp.example.com"
$env:MYWINECELLAR_MAIL_PORT = "587"          # STARTTLS; 465 für SSL
$env:MYWINECELLAR_MAIL_USERNAME = "konto@example.com"
$env:MYWINECELLAR_MAIL_PASSWORD = "..."
$env:MYWINECELLAR_MAIL_FROM = "konto@example.com"
```

Ohne `MYWINECELLAR_MAIL_SERVER` wird keine Mail verschickt, der Link steht dann im Terminal.
Die Links beginnen mit `MYWINECELLAR_BASE_URL` (Standard: `http://127.0.0.1:5000`).

## Tests

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
```
