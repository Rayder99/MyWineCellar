"""E-Mail-Versand per SMTP. Ohne MYWINECELLAR_MAIL_SERVER landet die Nachricht nur im Terminal."""
import smtplib
import ssl
from email.message import EmailMessage

import click
from flask import current_app


class MailError(Exception):
    pass


def send_mail(to, subject, body):
    """Gibt True zurück, wenn die Mail an den SMTP-Server übergeben wurde."""
    config = current_app.config
    server = config["MAIL_SERVER"]
    if not server:
        click.echo(f"No mail server configured. Message for {to}:\n\n{body}")
        return False

    message = EmailMessage()
    message["From"] = config["MAIL_FROM"] or config["MAIL_USERNAME"]
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    port = int(config["MAIL_PORT"])
    context = ssl.create_default_context()
    try:
        if port == 465:
            smtp = smtplib.SMTP_SSL(server, port, timeout=15, context=context)
        else:
            smtp = smtplib.SMTP(server, port, timeout=15)
        with smtp:
            if port != 465:
                smtp.starttls(context=context)
            if config["MAIL_USERNAME"]:
                smtp.login(str(config["MAIL_USERNAME"]), str(config["MAIL_PASSWORD"]))
            smtp.send_message(message)
    except (OSError, ValueError, smtplib.SMTPException) as error:
        raise MailError(str(error)) from error
    return True
