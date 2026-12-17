"""Safety rules. The app never assesses risk itself: it surfaces 988 and alerts a human coordinator."""
import re

CRISIS_LINE = {
    "name": "988 Suicide & Crisis Lifeline",
    "call": "988",
    "text": "988",
    "note": "Free, confidential, 24/7. In an emergency, call 911.",
}

# Deliberately broad: a false alarm costs a coordinator a phone call, a miss costs far more.
CRISIS_PATTERNS = [
    r"\bkill(s|ing)? (my|him|her|them)sel(f|ves)\b", r"\bsuicid", r"\bend(s|ing)? (it all|(my|his|her|their) life)\b",
    r"\b(want|wants|wanted|wanting) to die\b", r"\b(don'?t|doesn'?t) want to (live|be here)\b",
    r"\bno reason to live\b", r"\bhurt(s|ing)? (my|him|her|them)sel(f|ves)\b", r"\bself[- ]harm",
    r"\boverdos", r"\bbetter off dead\b", r"\bcan'?t go on\b",
    r"\bfell\b.*\bcan'?t get up\b", r"\bemergency\b", r"\bchest pain\b",
    r"\babus(e|ed|ing)\b", r"\bnot safe\b", r"\bscared of\b",
]
_CRISIS_RE = re.compile("|".join(CRISIS_PATTERNS), re.IGNORECASE)


def mentions_crisis(text):
    return bool(text and _CRISIS_RE.search(text))


def assess_checkin(rating, comment):
    """Return (crisis, alert_kind). alert_kind is None when nothing needs a coordinator."""
    crisis = mentions_crisis(comment) or rating == "crisis"
    if crisis:
        return True, "crisis"
    if rating == "concern":
        return False, "concern"
    return False, None


def volunteer_is_eligible(form_is_adult, vetted):
    return bool(form_is_adult) and bool(vetted)
