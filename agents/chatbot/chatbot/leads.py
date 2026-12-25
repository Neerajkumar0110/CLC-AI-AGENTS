"""Lead validation and scoring for leads captured in chat.

Five factors worth 20 points each (requirement, contact, budget, timeline,
purchase intent), then Hot 80-100, Warm 50-79, Nurture 30-49, Disqualified 0-29.
"""

import re

EMAIL_RE = re.compile(r"^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$", re.IGNORECASE)
HOT, WARM, NURTURE = 80, 50, 30


def clean(value) -> str | None:
    if value is None:
        return None
    value = " ".join(str(value).split())
    return value[:500] or None


def valid_email(value: str | None) -> bool:
    return bool(value and EMAIL_RE.match(value))


def phone_digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def valid_phone(value: str | None) -> bool:
    return 7 <= len(phone_digits(value)) <= 15


def category_for(score: int) -> str:
    if score >= HOT:
        return "Hot"
    if score >= WARM:
        return "Warm"
    if score >= NURTURE:
        return "Nurture"
    return "Disqualified"


def score_lead(lead: dict) -> dict:
    factors = [
        ("requirement", bool(lead.get("requirement")), "Requirement is described"),
        ("contact", valid_email(lead.get("email")) or valid_phone(lead.get("phone")), "Valid email or phone"),
        ("budget", bool(lead.get("budget")), "Budget is shared"),
        ("timeline", bool(lead.get("timeline")), "Timeline is shared"),
        ("purchase_intent", bool(lead.get("purchase_intent")), "Purchase intent is stated"),
    ]
    reasons = [{"factor": f, "points": 20 if ok else 0, "reason": text if ok else f"Missing: {f.replace('_', ' ')}"}
               for f, ok, text in factors]
    score = sum(r["points"] for r in reasons)
    missing = [r["factor"] for r in reasons if not r["points"]]
    return {"score": score, "category": category_for(score), "reasons": reasons, "missing": missing}


def contact_in_visitor_text(value: str | None, visitor_text: str, *, is_phone: bool = False) -> bool:
    """Contact details must come from the visitor's own messages, never from web pages
    or the model's imagination: this stops injected page text from creating leads."""
    if not value:
        return True
    if is_phone:
        digits = phone_digits(value)
        return bool(digits) and digits[-7:] in phone_digits(visitor_text)
    return value.lower() in visitor_text.lower()
