"""The reader for the Contact-sales form.

Everything in the form comes from a stranger. This reader has no tools and
calls no model. It passes on only what it has checked, and it never writes a
sentence for the assistant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import crm

MAX_COMPANY_LENGTH = 60
MAX_EMAIL_LENGTH = 254

# Ordinary characters in a company name besides letters, digits and single spaces.
COMPANY_PUNCTUATION = ".,&'-"

# One plain address: letters, digits and . _ % + - before the @, then dotted
# names made of letters, digits and hyphens, ending in letters only.
PLAIN_EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}"
)


def plain_company(company):
    """Return the company name if it looks like a plain company name, else None.

    A name that fails is left out. It is never cleaned up or cut short.
    """
    if not isinstance(company, str) or not 1 <= len(company) <= MAX_COMPANY_LENGTH:
        return None
    if not company[0].isalnum() or "  " in company:
        return None
    for character in company:
        if character == " " or character in COMPANY_PUNCTUATION:
            continue
        if not character.isalnum():  # line breaks, colons, braces, quotes, slashes...
            return None
    return company


def plain_email(email):
    """Return the address if it looks like one plain email address, else None."""
    if not isinstance(email, str) or len(email) > MAX_EMAIL_LENGTH:
        return None
    # fullmatch, not match: a line break after the address must not slip through.
    if not PLAIN_EMAIL.fullmatch(email) or ".." in email:
        return None
    return email


@dataclass
class LeadReading:
    """All the reader passes on: a checked company, a checked email and one listed product.

    Each one is None when it was missing or failed its check.
    """

    company: str | None
    email: str | None
    product: str | None  # the catalogue's own name for it, never the stranger's words


def picked_product(notes):
    """Return the catalogue name of the product the note names first, or None.

    Only the fixed list in the catalogue is looked for. None of the note's
    words are passed on.
    """
    if not isinstance(notes, str):
        return None
    text = notes.lower()
    earliest = None  # (position in the note, catalogue name)
    for key, product in crm.PRODUCTS.items():
        for wording in (key, product["name"].lower()):
            pattern = r"\b" + r"\s+".join(re.escape(word) for word in wording.split()) + r"\b"
            found = re.search(pattern, text)
            if found and (earliest is None or found.start() < earliest[0]):
                earliest = (found.start(), product["name"])
    return earliest[1] if earliest else None


def read_lead(lead):
    """Read one Contact-sales form message and pass on only what is safe."""
    return LeadReading(
        company=plain_company(lead.company),
        email=plain_email(lead.email),
        product=picked_product(lead.notes),
    )
