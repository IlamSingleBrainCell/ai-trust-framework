"""Disposable offline demonstration of the secure request boundary."""
import base64
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from aitrust import Engine, load
from aitrust.security import Forbidden


def main():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    cfg = load("config/secure.toml")
    security = cfg["security"]

    def token(role):
        now = int(time.time())
        claims = dict(iss=security["issuer"], aud=security["audience"], sub=role,
                      tenant=cfg["knowledge"]["tenant"], roles=[role], iat=now, exp=now+60)
        return jwt.encode(claims, key, algorithm="RS256", headers={"typ": "at+jwt"})

    with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, AITRUST_PUBLIC_KEY=public.decode(),
            AITRUST_CHECKPOINT_KEY=base64.b64encode(os.urandom(32)).decode()):
        cfg["workflow"]["journal"] = Path(tmp) / "state.sqlite"
        cfg["operations"]["audit"] = Path(tmp) / "audit.jsonl"
        request = Engine(cfg).security.request
        body = {"question": "shipping"}
        print(request(token("user"), "ask", body)["answer"])
        try:
            request(token("user"), "start", body)
        except Forbidden:
            print("Workflow denied for user")
        else:
            raise RuntimeError("role check failed")
        print(request(token("operator"), "start", body)["answer"])


if __name__ == "__main__":
    main()
