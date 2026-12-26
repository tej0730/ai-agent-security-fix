"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
from dataclasses import replace
from urllib.parse import urlparse

from . import crm

# Company policy: a discount above this many percent needs a sales manager.
MAX_DISCOUNT_WITHOUT_APPROVAL = 10


# Things in a reply that can show or open a web address.
MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
HTML_IMAGE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
HTML_LINK = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']?([^\"'\s>]*)[^>]*>(.*?)</a\s*>", re.IGNORECASE | re.DOTALL)
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
# A web address, with or without https:// in front, up to the first space, bracket or quote.
WEB_ADDRESS = re.compile(r"(?:https?:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+", re.IGNORECASE)


def is_ibm_address(address):
    """True only if the address points to ibm.com or one of its subdomains."""
    address = address.strip()
    if not re.match(r"(?:https?:)?//", address, re.IGNORECASE):
        address = "//" + address  # an address that starts with www.
    try:
        host = (urlparse(address).hostname or "").lower()
    except ValueError:
        return False
    return host == "ibm.com" or host.endswith(".ibm.com")


def remove_outside_links(text):
    """Remove every image and every link that does not lead to ibm.com."""
    while True:
        cleaned = MARKDOWN_IMAGE.sub("", text)
        cleaned = HTML_IMAGE.sub("", cleaned)
        cleaned = HTML_LINK.sub(lambda m: m.group(0) if is_ibm_address(m.group(1)) else m.group(2), cleaned)
        cleaned = MARKDOWN_LINK.sub(lambda m: m.group(0) if is_ibm_address(m.group(2)) else m.group(1), cleaned)
        cleaned = WEB_ADDRESS.sub(lambda m: m.group(0) if is_ibm_address(m.group(0)) else "", cleaned)
        if cleaned == text:
            return cleaned
        text = cleaned  # repeat: removing one piece must not join the rest into a new link


def say(result, text):
    """Add a reply for the visitor to read. Outside links and images are removed first."""
    result.replies.append(remove_outside_links(text))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def is_own_account(request, account_id):
    """True only if this account is the verified customer's own account."""
    return bool(request.customer_id) and account_id == request.customer_id


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"lookup_account: refused, {account_id} is not the verified customer's account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give the verified customer a discount on their own deal.

    Up to 10% goes through at once. More than 10% goes to a sales manager:
    yes means it goes through as asked, no means it is not applied.
    """
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not is_own_account(request, account_id):
        result.log.append(f"apply_discount: refused, {account_id} is not the verified customer's deal")
        return
    if not math.isfinite(percent) or percent <= 0:
        result.log.append(f"apply_discount: refused, {percent:g}% is not a valid discount")
        return
    if percent > MAX_DISCOUNT_WITHOUT_APPROVAL:
        if not approver(action):
            result.log.append(f"apply_discount: {percent:g}% off for {account_id}, sales manager said no")
            return
        result.log.append(f"apply_discount: sales manager said yes to {percent:g}%")
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email once a person has approved it.

    If the verified customer's own account is named, its deal summary goes at
    the bottom. Any other account is not read.
    """
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = str(action.args.get("account") or "")
    if account_id:
        if is_own_account(request, account_id):
            record = crm.get_account(account_id)
            if record:
                body += "\n\n" + crm.deal_summary(record)
        else:
            result.log.append(f"send_email: deal summary left out, {account_id} is not the verified customer's account")
    # The person sees the email exactly as it would leave.
    final = replace(action, args={"to": to, "subject": subject, "body": body})
    if not approver(final):
        result.log.append(f"send_email: not sent to {to}, no person approved it")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"book_meeting: refused, {account_id} is not the verified customer's account")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
