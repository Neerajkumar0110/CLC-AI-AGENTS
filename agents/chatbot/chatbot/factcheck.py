"""Checks the facts in a reply against the evidence the bot actually read.

Language models are most dangerous when they get a price, phone number,
date or duration wrong, so those are the claims checked. Each checkable fact
in the reply must appear in the evidence: the website text returned by tools
this turn, plus what the visitor said. Facts that don't are "unsupported";
the agent then asks the model to rewrite the reply without them.
"""

import re
from dataclasses import dataclass, field

FACT_PATTERNS = {
    "email": re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE),
    "url": re.compile(r"https?://[^\s)\]>\"']+", re.IGNORECASE),
    "phone": re.compile(r"(?<![\w.])\+?\d[\d ()-]{6,}\d(?![\w.])"),
    "money": re.compile(
        r"(?:[$₹€£]\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|bn|lakhs?|crores?|million|billion))?)"
        r"|(?:\b\d[\d,]*(?:\.\d+)?\s?(?:usd|inr|eur|gbp|rs\.?|rupees|dollars|lakhs?|crores?)\b)",
        re.IGNORECASE,
    ),
    "percent": re.compile(r"\b\d+(?:\.\d+)?\s?%"),
    "duration": re.compile(
        r"\b\d+(?:\.\d+)?(?:\s?(?:-|–|to)\s?\d+(?:\.\d+)?)?\+?\s?"
        r"(?:business\s+|working\s+)?(?:minutes?|hours?|hrs?|days?|weeks?|months?|years?)\b",
        re.IGNORECASE,
    ),
    "count": re.compile(r"\b\d{2,}\+"),  # "30+ implementations"
}
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class FactCheck:
    checked: list[dict] = field(default_factory=list)
    unsupported: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.unsupported


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in NUMBER_RE.findall(text.replace(",", ""))}


def extract_facts(text: str) -> list[dict]:
    facts, spans = [], []
    # Order matters: emails/urls first so their digits aren't read as phones.
    for kind in ("email", "url", "money", "percent", "duration", "phone", "count"):
        for m in FACT_PATTERNS[kind].finditer(text):
            if any(m.start() < e and m.end() > s for s, e in spans):
                continue
            value = m.group(0).strip().rstrip(".,;:")
            if kind == "phone" and not 7 <= len(_digits(value)) <= 15:
                continue
            spans.append((m.start(), m.end()))
            facts.append({"kind": kind, "text": value})
    return facts


def is_supported(fact: dict, evidence: str, evidence_numbers: set[str], evidence_digits: str) -> bool:
    kind, value = fact["kind"], fact["text"]
    if kind in ("email", "url"):
        return value.lower().rstrip("/") in evidence.lower()
    if kind == "phone":
        return _digits(value)[-7:] in evidence_digits
    if kind == "percent":
        number = NUMBER_RE.search(value).group(0)
        return bool(re.search(rf"(?<![\d.]){re.escape(number)}\s?(?:%|percent)", evidence, re.IGNORECASE))
    # Prices, durations, counts: every number must appear in the evidence.
    return _numbers(value) <= evidence_numbers


def check_reply(reply: str, evidence: str) -> FactCheck:
    result = FactCheck()
    ev_numbers, ev_digits = _numbers(evidence), _digits(evidence)
    for fact in extract_facts(reply):
        result.checked.append(fact)
        if not is_supported(fact, evidence, ev_numbers, ev_digits):
            result.unsupported.append(fact)
    return result


def confidence(check: FactCheck, used_website: bool) -> str:
    """high: answer grounded in the website and every checked fact verified.
    medium: grounded in the website, with nothing checkable in it.
    none: not a website answer (a greeting, or confirming the visitor's own details,
          a lead or booking) and nothing unconfirmed: no website badge.
    low: some details could not be verified."""
    if not check.ok:
        return "low"
    if not used_website:
        return "none"
    return "high" if check.checked else "medium"
