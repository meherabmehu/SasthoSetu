"""Public enquiries go only to the SasthoSetu team."""
import os
from email.message import EmailMessage

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.mail import send_message
from app.core.shared_limits import check_database_limit

router = APIRouter()


class Enquiry(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    message: str = Field(min_length=1, max_length=1500)


@router.post("/contact")
def contact(payload: Enquiry, request: Request):
    sender = os.getenv("SMTP_FROM")
    if not sender or not os.getenv("SMTP_HOST"):
        raise HTTPException(503, "Contact email unavailable")
    peer = request.client.host if request.client else "unknown"
    retry = check_database_limit(f"contact:{peer}", 3)
    if retry:
        raise HTTPException(429, "Try again shortly", headers={"Retry-After": str(retry)})
    mail = EmailMessage()
    mail["From"] = sender
    mail["To"] = "info@sasthosetu.org"
    mail["Reply-To"] = str(payload.email)
    mail["Subject"] = "SasthoSetu website enquiry"
    mail.set_content(f"{payload.name} <{payload.email}>\n\n{payload.message}")
    send_message(mail)
    return {"sent": True}
