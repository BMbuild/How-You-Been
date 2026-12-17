"""NYC Open Data (Socrata) connector: older adult centers near a pair, for "meet in person".

Set NYC_CENTERS_DATASET to the 4x4 id of the NYC Aging provider / Older Adult Center
dataset on data.cityofnewyork.us (e.g. "abcd-1234"). Optionally set NYC_OPENDATA_APP_TOKEN.
If the dataset is not configured or unreachable, the app falls back to clearly
labelled sample data so a live demo never breaks.
"""
import json
import os
import time
from pathlib import Path

import requests

BASE = "https://data.cityofnewyork.us/resource/{dataset}.json"
SAMPLE_FILE = Path(__file__).resolve().parent.parent / "data" / "sample_centers.json"
_cache = {}
CACHE_SECONDS = 3600


def _pick(rec, *needles):
    """Socrata column names vary between datasets: find the first column containing a needle."""
    for needle in needles:
        for k, v in rec.items():
            if needle in k.lower() and isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def normalize(rec):
    return {
        "name": _pick(rec, "program_name", "provider_name", "sponsor", "name", "site"),
        "borough": _pick(rec, "borough", "boro").title(),
        "address": _pick(rec, "address", "street"),
        "phone": _pick(rec, "phone", "telephone"),
        "activity": _pick(rec, "activity", "program_type", "service", "category", "type"),
    }


def _fetch(dataset):
    headers = {}
    token = os.environ.get("NYC_OPENDATA_APP_TOKEN")
    if token:
        headers["X-App-Token"] = token
    resp = requests.get(BASE.format(dataset=dataset), params={"$limit": 5000},
                        headers=headers, timeout=8)
    resp.raise_for_status()
    return [normalize(r) for r in resp.json()]


def _sample():
    with open(SAMPLE_FILE) as f:
        return json.load(f)


def all_centers():
    """Return (centers, source) where source is 'nyc_open_data' or 'sample'."""
    dataset = os.environ.get("NYC_CENTERS_DATASET", "").strip()
    if not dataset:
        return _sample(), "sample"
    hit = _cache.get(dataset)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1], "nyc_open_data"
    try:
        centers = _fetch(dataset)
    except (requests.RequestException, ValueError):
        return _sample(), "sample"
    _cache[dataset] = (time.time(), centers)
    return centers, "nyc_open_data"


def centers_near(borough, interests=(), limit=3):
    centers, source = all_centers()
    local = [c for c in centers if c.get("borough", "").lower() == (borough or "").lower()]
    wanted = {i.lower() for i in interests}

    def relevance(c):
        text = (c.get("activity", "") + " " + c.get("name", "")).lower()
        return sum(1 for w in wanted if w in text)

    local.sort(key=relevance, reverse=True)
    return local[:limit], source
