"""E-mail delivery. Messages carry only a title and a link: requirement content stays in the
platform, behind its access control (data minimisation)."""

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings

logger = logging.getLogger("app.notifications.email")


def send_email(settings: Settings, to: str, subject: str, link: str | None) -> bool:
    """Send one message. Returns False when e-mail is switched off."""
    if settings.email_mode == "off":
        return False
    if settings.email_mode == "console":
        # Recipient domain and subject only; never the full address or body in logs.
        logger.info(
            "email (console mode)", extra={"to_domain": to.split("@")[-1], "subject": subject}
        )
        return True
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(
        f"{subject}\n\nOpen the AI SDLC Platform to view it: {link or settings.public_app_url}\n\n"
        "This message contains no requirement content by design."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(msg)
    return True
