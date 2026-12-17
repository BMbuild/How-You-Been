"""Suggest senior/volunteer pairs. The app only proposes: a coordinator approves every match."""

LANGUAGE_WEIGHT = 50   # a shared language is required: no shared language, no suggestion
AVAILABILITY_WEIGHT = 10
INTEREST_WEIGHT = 8
BOROUGH_WEIGHT = 15


def _norm(values):
    return {v.strip().lower() for v in values or [] if v and v.strip()}


def score_pair(senior, volunteer):
    """Return (score, reasons) or (None, reasons) when the pair is not eligible."""
    if not volunteer.get("is_adult") or not volunteer.get("vetted"):
        return None, ["Volunteer is not yet vetted by the partner org"]

    langs = _norm(senior["languages"]) & _norm(volunteer["languages"])
    if not langs:
        return None, ["No shared language"]
    slots = _norm(senior["availability"]) & _norm(volunteer["availability"])
    if not slots:
        return None, ["No overlapping availability"]

    score = LANGUAGE_WEIGHT + AVAILABILITY_WEIGHT * len(slots)
    reasons = [
        "Speaks " + ", ".join(sorted(l.title() for l in langs)),
        "Both free: " + ", ".join(sorted(s.replace("_", " ") for s in slots)),
    ]

    shared = _norm(senior["interests"]) & _norm(volunteer["interests"])
    if shared:
        score += INTEREST_WEIGHT * len(shared)
        reasons.append("Shared interests: " + ", ".join(sorted(shared)))

    if senior["borough"].lower() == volunteer["borough"].lower():
        score += BOROUGH_WEIGHT
        reasons.append(f"Both in {senior['borough']} (in-person visits possible later)")

    return score, reasons


def suggest(seniors, volunteers, busy_senior_ids=(), busy_volunteer_ids=(), limit=3):
    """For each unmatched senior, the best few eligible volunteers."""
    busy_s, busy_v = set(busy_senior_ids), set(busy_volunteer_ids)
    out = []
    for s in seniors:
        if s["id"] in busy_s:
            continue
        options = []
        for v in volunteers:
            if v["id"] in busy_v:
                continue
            score, reasons = score_pair(s, v)
            if score is not None:
                options.append({"volunteer": v, "score": score, "reasons": reasons})
        options.sort(key=lambda o: o["score"], reverse=True)
        out.append({"senior": s, "options": options[:limit]})
    return out
