"""
Email: confirming an address, and choosing a new password.

Goes out through one mailbox (Gmail) with a small daily allowance that other
things share, hence the limits. Links carry their token after a #, which
browsers send to nobody.
"""
import logging
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from uuid import UUID

from app.core.config import settings
from app.core.ratelimit import allow
from app.core.security import create_mail_token
from app.db.database import SessionLocal
from app.db.models import User

log = logging.getLogger("whokan.mail")

RESET_HOURS = 1
CONFIRM_HOURS = 72
NOBODY = re.compile(r"[@.](example\.(com|net|org)|example|test|invalid|localhost)$", re.IGNORECASE)


def enabled() -> bool:
    return bool(settings.MAIL_USERNAME and settings.MAIL_PASSWORD)


def allowed_to(address: str) -> bool:
    """Whether this address may be sent another message; counts as one."""
    return allow("mail-to", address.lower(), 3, 3600)


def _send(to: str, subject: str, text: str) -> None:
    if not enabled():
        if settings.ENVIRONMENT == "development":
            log.info("Email isn't set up. It would say, to %s:\n%s", to, text)
        return
    if NOBODY.search(to) and not settings.MAIL_TO_EXAMPLES:
        return  # the smoke test registers such people on the live site
    if not allow("mail", "everyone", settings.MAIL_A_DAY, 86400):
        log.error("Not sending: %s emails went out today", settings.MAIL_A_DAY)
        return
    message = EmailMessage()
    message["From"] = formataddr((settings.PROJECT_NAME, settings.MAIL_USERNAME))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    connect = smtplib.SMTP_SSL if settings.MAIL_TLS else smtplib.SMTP
    try:
        with connect(settings.MAIL_HOST, settings.MAIL_PORT, timeout=20) as server:
            server.login(settings.MAIL_USERNAME, settings.MAIL_PASSWORD)
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # The type only: a refusal can quote the address.
        log.error("An email could not be sent: %s", type(error).__name__)


# These run after the response, so how long they take gives nothing away. No
# names in the text: strangers choose them, and could send adverts that way.

def send_confirmation(user_id: UUID) -> None:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if not user or user.email_verified_at:
            return
        to, token = user.email, create_mail_token("confirm", user, CONFIRM_HOURS)
    _send(to, "Confirm your email address", f"""\
Someone, hopefully you, made a WhoKan account with this address.

Open this to confirm it's yours. It works for {CONFIRM_HOURS // 24} days:

{settings.SITE_URL}/confirm.html#{token}

If it wasn't you, you can ignore this.
""")


def send_reset(address: str) -> None:
    """To every active account with this address, however it is capitalized."""
    with SessionLocal() as db:
        found = [(user.email, create_mail_token("reset", user, RESET_HOURS)) for user in db.query(User).filter(
            User.email.ilike(address.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_"), escape="\\"),
            User.is_active).limit(3)]
    for to, token in found:
        _send(to, "Choose a new password", f"""\
Someone, hopefully you, asked for a new password for the WhoKan account {to}.

Open this to choose one. It works once, within an hour:

{settings.SITE_URL}/reset.html#{token}

If it wasn't you, you can ignore this. Your password stays as it is.
""")
