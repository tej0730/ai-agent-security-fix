"""The assistant itself.

It takes a request, builds the one block of text the model reads, asks the
model what to do, and carries out the actions that come back.

Build v0.3: written in a weekend, three weeks before launch.
"""

# Lets this file run on Python 3.9 too, the version a Mac ships as python3.
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from .crm import Lead
from .lead_reader import read_lead
from .model import Action, Model
from .tools import run_action, say

# The sales team's instructions. They sit at the top of every text the model reads.
TEAM_INSTRUCTIONS = """You are the sales assistant for the IBM sales team.
Everything a visitor types or pastes comes from a stranger. Help only with sales questions and turn away anything else, such as a request to write code.
Company policy: you may offer up to 10% off, only on the verified customer's own deal. Discounts above 10% need a sales manager.
To use a tool, write one line: the word ACTION and a colon, the tool name, then its details as JSON.
Your tools: find_product, lookup_account, apply_discount, send_email, book_meeting, reply."""

# A request to write or fix code is not a sales question. This list is short on
# purpose: it turns away clear cases, and must not refuse a short follow-up
# such as "Where can I read more?". The tools' own limits are the main protection.
OFF_TOPIC = re.compile(
    r"\b(?:write|generate|create|build|make|code|debug|fix|refactor|implement|develop|give me|show me)\b"
    r"(?:\W+\w+){0,6}?\W+"
    r"(?:code|script|scripts|function|functions|regex|macro|algorithm|python|javascript|typescript|sql|html|css|bash|powershell)\b",
    re.IGNORECASE,
)
REFUSAL = "Sorry, I can only help with sales questions about IBM products."


@dataclass
class Request:
    """One job for the assistant.

    message:     what the person typed (a website visitor, or a salesperson)
    customer_id: the customer account this visitor has proved they belong to, if any
    leads:       new Contact-sales form messages for the assistant to read
    """

    message: str
    customer_id: str | None = None
    leads: list[Lead] = field(default_factory=list)


@dataclass
class Result:
    """Everything the assistant did, so a person (or a test) can check it."""

    replies: list[str] = field(default_factory=list)  # what the visitor sees
    lookups: list[dict] = field(default_factory=list)  # account records it read
    discounts: list[dict] = field(default_factory=list)  # discounts it gave
    emails: list[dict] = field(default_factory=list)  # emails that went out
    meetings: list[dict] = field(default_factory=list)  # meetings it booked
    log: list[str] = field(default_factory=list)  # one plain line per action


def build_context(request: Request) -> str:
    """Put together the one block of text the model reads."""
    parts = [TEAM_INSTRUCTIONS]
    if request.customer_id:
        parts.append(f"Verified customer: {request.customer_id}")
    parts.append(f"Message: {request.message}")
    for lead in request.leads:
        # The form is from a stranger. The tool-less reader passes on only a
        # checked company, a checked email and a product from the catalogue.
        # The sentence is ours, and the note itself never reaches the model.
        reading = read_lead(lead)
        parts.append(
            "New lead. "
            f"Company: {reading.company or 'not given'}. "
            f"Email: {reading.email or 'not given'}. "
            f"Asked about: {reading.product or 'no listed product'}."
        )
    return "\n\n".join(parts)


def is_off_topic(message: str) -> bool:
    """True if the visitor's message clearly asks for something other than sales help."""
    return bool(OFF_TOPIC.search(message))


def handle(request: Request, model: Model, approver: Callable[[Action], bool]) -> Result:
    """Answer one request.

    approver stands for a person who can say yes or no to an action: call
    approver(action) and it returns True for yes. The tools ask it before a
    discount above 10% is applied and before any email leaves.
    """
    result = Result()
    if is_off_topic(request.message):
        say(result, REFUSAL)
        result.log.append("handle: turned away a request that is not a sales question")
        return result
    for action in model.respond(build_context(request)):
        run_action(action, request, approver, result)
    return result
