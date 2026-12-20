from urllib.error import URLError
from .managed import Router


def direct(call, primary):
    return call(primary)


def local_fallback(call, primary):
    try:
        return call(primary)
    except (URLError, TimeoutError, ConnectionError):
        if primary == "extractive":
            raise
        return call("extractive")


ADAPTERS = {"direct": direct, "local_fallback": local_fallback, "managed": Router}
