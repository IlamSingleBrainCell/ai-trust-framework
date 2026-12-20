import re


def basic(text, policy, phase):
    return (isinstance(text, str) and bool(text.strip())
            and len(text) <= policy[f"max_{phase}_chars"]
            and not any(term.casefold() in text.casefold() for term in policy["blocked_terms"]))


def no_email(text, policy, phase):
    return basic(text, policy, phase) and not re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", text)


ADAPTERS = {"basic": basic, "no_email": no_email}
