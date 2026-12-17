"""Conversation starters from shared interests. Uses the Claude API when ANTHROPIC_API_KEY is set,
otherwise friendly templates. Only first names and interests are sent, never phone numbers or notes."""
import os

TEMPLATES = {
    "music": "What song always takes you back to when you were young?",
    "cooking": "What's a dish someone in your family used to make that you still think about?",
    "baseball": "Who was your favorite player growing up?",
    "gardening": "What's the best thing you've ever grown?",
    "books": "What's a book you've read more than once?",
    "movies": "What movie could you watch again tonight?",
    "history": "What's a change in New York you've seen with your own eyes?",
    "travel": "Where's the farthest you've ever been from home?",
    "art": "Is there a painting or a piece of art you remember well?",
    "chess": "Who taught you to play chess?",
    "dance": "What music did people dance to when you were twenty?",
    "faith": "Is there a tradition or holiday that means a lot to you?",
    "family": "Who in your family are you most like?",
}
GENERIC = [
    "What neighborhood did you grow up in, and what was your street like?",
    "What's something that made you smile this week?",
    "What's a piece of advice you'd give your younger self?",
]


def template_starters(shared_interests, n=3):
    out = [TEMPLATES[i] for i in shared_interests if i in TEMPLATES]
    return (out + GENERIC)[:n]


def generate(shared_interests, language="English", n=3):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return template_starters(shared_interests, n), "templates"
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key)
        prompt = (
            f"Write {n} warm, simple conversation starters for a friendly phone call between "
            f"an older adult in New York City and a volunteer. Shared interests: "
            f"{', '.join(shared_interests) or 'none listed'}. Write them in {language}. "
            "Avoid health, money, loss and other sensitive topics. "
            "Return one question per line, no numbering."
        )
        msg = client.messages.create(
            model=os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5"),
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        lines = [l.strip(" -•\t") for l in text.splitlines() if l.strip()]
        return (lines[:n] or template_starters(shared_interests, n)), "claude"
    except Exception:  # the demo must never break because an API call failed
        return template_starters(shared_interests, n), "templates"
