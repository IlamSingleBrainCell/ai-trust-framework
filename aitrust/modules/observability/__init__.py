import time


def metadata(trace, status, model, start, calls):
    return {"trace": trace, "time": time.time(), "status": status, "model": model,
            "duration_ms": round(1000 * (time.monotonic() - start)), "remote_calls": calls}


ADAPTERS = {"metadata": metadata}
