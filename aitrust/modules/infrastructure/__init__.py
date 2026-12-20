import os
import tempfile


def preflight(cfg):
    path = cfg["operations"]["audit"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=path.parent):
        pass
    if path.exists() and (not path.is_file() or not os.access(path, os.W_OK)):
        raise ValueError("audit target is not writable")
    if cfg["model"]["provider"] == "chat" and not os.getenv(cfg["model"]["key_env"]):
        raise ValueError("missing model credential")
    return {"audit_directory": "writable", "model_credentials": "checked"}


ADAPTERS = {"local": preflight}
