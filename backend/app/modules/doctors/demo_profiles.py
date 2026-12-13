"""Fictional doctor profiles must be labelled as such wherever a doctor is listed.

The seed script creates a demo doctor and fifty seeded doctors so the booking
flow has someone to book. They are not real clinicians, yet they carry
registration-style numbers and were shown with a "BMDC verified" badge,
indistinguishable from a real, verified doctor. Every one of their accounts
uses the project's own demo e-mail domain, which is what identifies them.
"""
from __future__ import annotations

from typing import Optional

DEMO_EMAIL_DOMAIN = "sasthosetu.gov.bd"


def is_demo_profile(email: Optional[str]) -> bool:
    """True for the demo doctor and the seeded doctors (any address on the demo domain)."""
    if not email or "@" not in email:
        return False
    domain = email.rsplit("@", 1)[1].strip().lower()
    return domain == DEMO_EMAIL_DOMAIN or domain.endswith("." + DEMO_EMAIL_DOMAIN)
