import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


def load(overlay=None, root="."):
    """Read the project defaults and a strictly typed, partial TOML overlay."""
    base = Path(root).resolve()
    cfg = tomllib.loads((base / "config/default.toml").read_text(encoding="utf-8"))
    if overlay:
        for group, changes in tomllib.loads(Path(overlay).read_text(encoding="utf-8")).items():
            if group not in cfg or not isinstance(changes, dict):
                raise ValueError(f"unknown section {group}")
            for key, val in changes.items():
                if key not in cfg[group] or type(val) is not type(cfg[group][key]):
                    raise ValueError(f"unknown or mistyped setting {group}.{key}")
                cfg[group][key] = val
    for group in cfg.values():
        for key, value in group.items():
            if type(value) is int and value < (0 if key in ("max_remote_calls","overlap") else 1):
                raise ValueError(f"invalid limit {key}")
            if key != "routes" and isinstance(value, list) and any(not isinstance(x, str) or not x.strip() for x in value):
                raise ValueError(f"invalid list {key}")
    model = cfg["model"]
    if model["provider"] == "chat":
        url = urlsplit(model["endpoint"])
        local = url.hostname in ("localhost", "127.0.0.1", "::1")
        if not url.hostname or url.username is not None or url.fragment or url.query or (
            url.scheme != "https" and not (local and url.scheme == "http")
        ):
            raise ValueError("use HTTPS or loopback HTTP for the gateway")
        if model["name"].startswith("replace-") or not model["name"].strip():
            raise ValueError("configure the served model name")
    for key in (model["key_env"], cfg["server"]["token_env"]):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError("invalid environment variable name")
    if cfg["server"]["port"] > 65535:
        raise ValueError("invalid port")
    for section, key in [("operations", "audit"), ("retrieval", "source"), ("knowledge", "directory")]:
        path = (base / cfg[section][key]).resolve()
        if not path.is_relative_to(base):
            raise ValueError("file path outside project")
        cfg[section][key] = path
    if cfg["operations"]["audit"] == cfg["retrieval"]["source"]:
        raise ValueError("separate audit and source paths")
    directory = cfg["knowledge"]["directory"]
    if any(path.is_relative_to(directory) for path in (cfg["operations"]["audit"], cfg["retrieval"]["source"])):
        raise ValueError("keep source and audit files outside the knowledge directory")
    from .agents.plan import configure
    configure(cfg, base)
    return cfg
