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
    "বাগেরহাট": "bagerhat", "বান্দরবান": "bandarban", "বরগুনা": "barguna", "ভোলা": "bhola",
    "ব্রাহ্মণবাড়িয়া": "brahmanbaria", "চাঁদপুর": "chandpur", "চাঁপাইনবাবগঞ্জ": "chapainawabganj",
    "চুয়াডাঙ্গা": "chuadanga", "কক্সবাজার": "cox's bazar", "cox’s bazar": "cox's bazar",
    "দিনাজপুর": "dinajpur", "ফরিদপুর": "faridpur", "ফেনী": "feni", "গাইবান্ধা": "gaibandha",
    "গোপালগঞ্জ": "gopalganj", "হবিগঞ্জ": "habiganj", "জামালপুর": "jamalpur", "ঝালকাঠি": "jhalokathi",
    "ঝিনাইদহ": "jhenaidah", "জয়পুরহাট": "joypurhat", "খাগড়াছড়ি": "khagrachari",
    "কিশোরগঞ্জ": "kishoreganj", "কুড়িগ্রাম": "kurigram", "কুষ্টিয়া": "kushtia",
    "লক্ষ্মীপুর": "lakshmipur", "লালমনিরহাট": "lalmonirhat", "মাদারীপুর": "madaripur",
    "মাগুরা": "magura", "মানিকগঞ্জ": "manikganj", "মৌলভীবাজার": "maulvibazar",
    "মেহেরপুর": "meherpur", "মুন্সিগঞ্জ": "munshiganj", "নওগাঁ": "naogaon", "নড়াইল": "narail",
    "নরসিংদী": "narsingdi", "নাটোর": "natore", "নেত্রকোণা": "netrakona", "নেত্রকোনা": "netrakona",
    "নীলফামারী": "nilphamari", "নোয়াখালী": "noakhali", "পাবনা": "pabna", "পঞ্চগড়": "panchagarh",
    "পটুয়াখালী": "patuakhali", "পিরোজপুর": "pirojpur", "রাজবাড়ী": "rajbari", "রাঙ্গামাটি": "rangamati",
    "রাঙামাটি": "rangamati", "সাতক্ষীরা": "satkhira", "শরীয়তপুর": "shariatpur", "শেরপুর": "sherpur",
    "সিরাজগঞ্জ": "sirajganj", "সুনামগঞ্জ": "sunamganj", "টাঙ্গাইল": "tangail", "ঠাকুরগাঁও": "thakurgaon",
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
