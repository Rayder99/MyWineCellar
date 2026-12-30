# MyWineCellar

Flask-App zum Verwalten von Lieblingsweinen (SQLite, inklusive Etikettenfotos). Oberfläche auf Englisch.

## Start (Windows, PowerShell)

Die App kann auch mit den Batch-Dateien im Projektordner gestartet werden:

- `start.bat` startet sie normal.
- `start-debug.bat` startet sie im Debug-Modus.

Beide aktivieren zuerst die vorhandene `.venv`-Umgebung. Falls sie noch fehlt:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Alternativ manuell in PowerShell starten:

```powershell
.\.venv\Scripts\python -m flask --app mywinecellar create-user NAME
.\.venv\Scripts\python -m flask --app mywinecellar run
```

Linux/macOS: `python3 -m venv .venv`, danach `.venv/bin/python` statt `.\.venv\Scripts\python`.

Danach http://127.0.0.1:5000 öffnen. Die Datenbank wird beim ersten Start angelegt.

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
.\.venv\Scripts\python -m flask --app mywinecellar create-user NAME
.\.venv\Scripts\python -m flask --app mywinecellar send-confirmation NAME
.\.venv\Scripts\python -m flask --app mywinecellar set-password NAME
.\.venv\Scripts\python -m flask --app mywinecellar delete-user NAME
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
