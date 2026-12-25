"""Shared SMTP transport for account links and public enquiries."""
import os
import smtplib
import ssl

from fastapi import HTTPException


def send_message(message):
    host = os.environ.get("SMTP_HOST")
    if not host or not message["From"]:
        raise HTTPException(status_code=503, detail="Email delivery is not configured")
    try:
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            username = os.environ.get("SMTP_USERNAME", "")
            if username:
                smtp.login(username, os.environ.get("SMTP_PASSWORD", ""))
            smtp.send_message(message)
    except (OSError, ValueError, smtplib.SMTPException) as error:
        raise HTTPException(status_code=503, detail="Email delivery is unavailable. Try again later.") from error
