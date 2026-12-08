"""Sends the verification code by email (Gmail SMTP, standard library only)."""
import json
import smtplib
from email.message import EmailMessage
from pathlib import Path

CONFIG = Path(__file__).parent / "email_config.json"


def settings():
    """Return (email, app password), or None if email is not set up."""
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        email = data["email"].strip()
        password = data["app_password"].replace(" ", "")
    except (OSError, ValueError, KeyError, AttributeError):
        return None
    return (email, password) if email and password else None


def send_code(to_email, code):
    """Returns 'sent', 'terminal' (email not set up) or 'failed'."""
    config = settings()
    if config is None:
        print(f"\n*** Email not set up. Code for {to_email}: {code} ***\n",
              flush=True)
        return "terminal"
    message = EmailMessage()
    message["Subject"] = "Your Barangay Service Center verification code"
    message["From"] = config[0]
    message["To"] = to_email
    message.set_content(f"Your verification code is {code}.\n"
                        "It expires in 10 minutes.\n\n"
                        "If you did not register, ignore this email.")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(*config)
            server.send_message(message)
    except (OSError, smtplib.SMTPException, UnicodeError) as error:
        print(f"Email could not be sent: {error}", flush=True)
        return "failed"
    return "sent"
