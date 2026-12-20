import re
from ..data import read_json


def tokens(text):
    stop = {"the", "a", "is", "how", "what", "are", "for", "and", "do", "i", "to", "my"}
    return set(re.findall(r"\w+", text.casefold())) - stop


def rank(question, cfg, normalized=False):
    terms = tokens(question)
    ranked = []
    for row in cfg.get("reader", read_json)(cfg["source"]):
        words = tokens(row["text"])
        count = len(terms & words)
        if count >= cfg["min_matches"]:
            score = count / len(terms | words) if normalized else count
            ranked.append((score, row))
    ranked.sort(key=lambda pair: -pair[0])
    return [row for _, row in ranked[:cfg["top_k"]]]


def keyword(question, cfg):
    return rank(question, cfg)


def jaccard(question, cfg):
    return rank(question, cfg, normalized=True)
