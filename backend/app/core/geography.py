"""Distance and district matching shared by the local care directories."""

from math import asin, cos, radians, sin, sqrt

from fastapi import HTTPException

DEFAULT_SEARCH_KM = 25
DISTRICT_ALIASES = {
    "চট্টগ্রাম": "chattogram", "চট্রগ্রাম": "chattogram", "chittagong": "chattogram",
    "ঢাকা": "dhaka", "dacca": "dhaka", "সিলেট": "sylhet", "রাজশাহী": "rajshahi",
    "খুলনা": "khulna", "বরিশাল": "barishal", "barisal": "barishal", "রংপুর": "rangpur",
    "ময়মনসিংহ": "mymensingh", "ময়মনসিংহ": "mymensingh", "গাজীপুর": "gazipur",
    "কুমিল্লা": "cumilla", "comilla": "cumilla", "নারায়ণগঞ্জ": "narayanganj",
    "যশোর": "jashore", "jessore": "jashore", "বগুড়া": "bogura", "bogra": "bogura",
}


def district_key(value):
    key = " ".join((value or "").casefold().split())
    return DISTRICT_ALIASES.get(key, key)


def check_location(latitude, longitude):
    if (latitude is None) != (longitude is None):
        raise HTTPException(status_code=422, detail="Provide both latitude and longitude")
    return latitude is not None and longitude is not None


def haversine_km(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return None
    a = (
        sin(radians(lat2 - lat1) / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    )
    return round(12742 * asin(sqrt(min(1.0, a))), 2)
