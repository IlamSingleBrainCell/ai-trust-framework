"""Per-engine state. Engine serializes calls, including bounded backoff."""
import math
import ssl
import time
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal
from urllib.error import HTTPError, URLError

from ...providers import validate_route

PRICES = ("input_usd_per_million", "output_usd_per_million")


class Unavailable(Exception):
    pass


@dataclass
class Health:
    failures: int = 0
    resume: float = 0
    attempts: deque = field(default_factory=deque)


def retryable(exc):
    if isinstance(exc, HTTPError):
        return exc.code in (408, 429, 500, 502, 503, 504)
    if isinstance(exc, URLError):
        return not isinstance(exc.reason, ssl.SSLError)
    return isinstance(exc, (TimeoutError, ConnectionError))


def price(route, incoming, outgoing):
    if not all(k in route for k in PRICES):
        return None
    total = sum(Decimal(str(route[k])) * count for k, count in zip(PRICES, (incoming, outgoing)))
    return total / 1_000_000


def usage(route, incoming, outgoing):
    if not all(type(n) is int and 0 <= n < 10**12 for n in (incoming, outgoing)):
        return {"input_tokens": None, "output_tokens": None, "estimated_usd": None}
    cost = price(route, incoming, outgoing)
    return {"input_tokens": incoming, "output_tokens": outgoing,
            "estimated_usd": str(cost) if cost is not None else None}


class Router:
    def __init__(self, settings, clock=time.monotonic, sleep=time.sleep):
        self.cfg = settings
        self.clock, self.sleep = clock, sleep
        self.cursor = 0
        self.routes = {}
        self.health = {}
        if settings["strategy"] not in ("priority", "round_robin", "cost"):
            raise ValueError("invalid strategy")
        if not isinstance(settings["routes"], list) or not 1 <= len(settings["routes"]) <= 32:
            raise ValueError("configure 1 to 32 trusted routes")
        for key, upper in {"max_attempts": 8, "backoff_ms": 2000, "failure_threshold": 100,
                           "cooldown_seconds": 86400, "requests_per_minute": 100000,
                           "max_tokens": 1000000}.items():
            if type(settings[key]) is not int or not 1 <= settings[key] <= upper:
                raise ValueError("invalid routing limit " + key)
        for route in settings["routes"]:
            validate_route(route)
            if route["id"] in self.routes:
                raise ValueError("duplicate route ID")
            if settings["strategy"] == "cost" or any(k in route for k in PRICES):
                for key in PRICES:
                    value = route.get(key)
                    if type(value) not in (int, float) or not 0 <= value <= 1e9 or not math.isfinite(value):
                        raise ValueError("configure both nonnegative prices per million tokens")
            self.routes[route["id"]] = route
            self.health[route["id"]] = Health()

    def order(self, input_estimate):
        ids = list(self.routes)
        if self.cfg["strategy"] == "round_robin":
            i = self.cursor
            self.cursor = (i + 1) % len(ids)
            return ids[i:] + ids[:i]
        if self.cfg["strategy"] == "cost":
            return sorted(ids, key=lambda k: price(self.routes[k], input_estimate, self.cfg["max_tokens"]))
        return ids

    def dispatch(self, call, input_estimate):
        order = self.order(input_estimate)
        attempts = 0
        while attempts < self.cfg["max_attempts"]:
            before = attempts
            for name in order:
                state = self.health[name]
                now = self.clock()
                while state.attempts and state.attempts[0] <= now - 60:
                    state.attempts.popleft()
                if now < state.resume or len(state.attempts) >= self.cfg["requests_per_minute"]:
                    continue
                state.attempts.append(now)
                attempts += 1
                try:
                    result = call(name)
                except (URLError, TimeoutError, ConnectionError) as exc:
                    if not retryable(exc):
                        if isinstance(exc, HTTPError):
                            exc.close()
                        raise
                    now = self.clock()
                    state.failures += 1
                    if state.failures >= self.cfg["failure_threshold"]:
                        state.resume = now + self.cfg["cooldown_seconds"]
                    if isinstance(exc, HTTPError):
                        delay = (exc.headers or {}).get("Retry-After")
                        if delay:
                            state.resume = max(state.resume, now + retry_delay(delay))
                        exc.close()
                    if attempts == self.cfg["max_attempts"]:
                        raise Unavailable from exc
                else:
                    state.failures = 0
                    state.resume = 0
                    return result
            if before == attempts:
                raise Unavailable
            self.sleep(min(2, self.cfg["backoff_ms"] * 2**(attempts-1) / 1000))
        raise Unavailable


def retry_delay(value):
    from email.utils import parsedate_to_datetime
    try:
        return max(0, min(int(value), 2**63-1))
    except ValueError:
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return 60
