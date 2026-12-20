"""Authenticated entry point for requests from outside the trusted host."""
import hashlib
import json
import os
import time
import uuid

from .services import Unavailable, checkpoint_key, exchange, redact, validate_url

ROLES = {"preview":"admin", "ask": "user", "tool": "operator", "start": "operator",
         "approve": "reviewer", "reject": "reviewer", "status": "reviewer"}


class Unauthorized(ValueError):
    pass


class Forbidden(ValueError):
    pass


class Security:
    def __init__(self, engine):
        self.engine = engine
        self.cfg = cfg = engine.cfg["security"]
        self.tenant = engine.cfg["knowledge"]["tenant"]
        self.cipher = None
        if not cfg["enabled"]:
            return
        import jwt
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
        self.jwt = jwt
        for name in ("opa_url", "vault_url", "presidio_url"):
            if cfg[name]:
                validate_url(cfg[name])
        if not cfg["issuer"].strip() or not cfg["audience"].strip():
            raise ValueError("set token issuer and audience")
        try:
            self.key = load_pem_public_key(os.environ[cfg["public_key_env"]].encode())
            if not isinstance(self.key, RSAPublicKey) or self.key.key_size < 2048:
                raise ValueError
        except Exception:
            raise ValueError("set a valid RSA public key of at least 2048 bits") from None
        if engine.cfg["workflow"]["plan"]:
            self.cipher = checkpoint_key(cfg)

    def clean(self, text):
        return redact(self.cfg, text)

    def identity(self, token):
        try:
            if self.jwt.get_unverified_header(token).get("typ") != "at+jwt":
                raise ValueError
            claims = self.jwt.decode(token, self.key, algorithms=["RS256"],
                                     issuer=self.cfg["issuer"], audience=self.cfg["audience"],
                                     options={"require": ["sub", "iat", "exp", "tenant", "roles"]})
            roles = claims["roles"]
            if (not isinstance(roles, list) or not all(isinstance(x, str) for x in roles)
                    or not isinstance(claims["sub"], str) or not claims["sub"].strip()
                    or any(type(claims[k]) is not int for k in ("exp", "iat"))):
                raise ValueError
            actor = hashlib.sha256(json.dumps([claims["iss"], claims["sub"]]).encode()).hexdigest()
            return actor, claims["tenant"], roles
        except Exception:
            raise Unauthorized("invalid access token") from None

    def record(self, trace, actor, action, outcome):
        engine = self.engine
        engine.adapters["storage"](engine.cfg["operations"]["audit"], {
            "trace": trace, "timestamp": time.time(), "tenant": self.tenant, "actor": actor,
            "action": action, "status": outcome, "event": "security"})

    def request(self, token, action, body):
        return self._request(lambda: self.identity(token), action, body)

    def _request(self, identify, action, body, *, handler=None):
        if action == 'preview' and handler is None:
            raise Forbidden('preview requires builder')
        if not self.cfg["enabled"] or action not in ROLES or action == "tool":
            raise Forbidden("unsupported operation")
        if action == "ask" and body.get("tool") is not None:
            action = "tool"
        trace, actor = uuid.uuid4().hex, None
        try:
            actor, tenant, roles = identify()
            if tenant != self.tenant or ROLES[action] not in roles:
                raise Forbidden("access denied")
            if action == "tool" and body["tool"] not in self.engine.cfg["policy"]["tools"]:
                raise Forbidden("tool denied")
            if self.cfg["opa_url"]:
                context = {"actor": actor, "tenant": tenant, "roles": roles, "action": action,
                           "tool": body["tool"] if action == "tool" else None}
                decision = exchange(self.cfg["opa_url"], self.cfg["timeout_seconds"], {"input": context})
                if not isinstance(decision, dict) or decision.get("result") is not True:
                    raise Forbidden("policy denied")
            self.record(trace, actor, action, "authorized")
            result = self.dispatch(action, actor, body) if handler is None else handler(body["question"])
        except (Unauthorized, Forbidden):
            self.record(trace, actor, action, "denied")
            raise
        except Exception:
            self.record(trace, actor, action, "error")
            raise
        self.record(trace, actor, action, result["status"])
        return result

    def dispatch(self, action, actor, body):
        from ..agents import Workflow
        if action in ("ask", "tool"):
            if set(body) - {"question", "tool"}:
                raise ValueError("invalid question fields")
            return self.engine.run(body["question"], body.get("tool"))
        required = {"start": {"question"}, "status": {"run_id"}}.get(action, {"run_id", "approval_id"})
        if set(body) != required or not all(isinstance(v, str) for v in body.values()):
            raise ValueError("invalid workflow fields")
        flow = Workflow(self.engine)
        if action == "start":
            return flow.start(body["question"], actor)
        if action == "status":
            return flow.status(body["run_id"])
        return flow.decision(body["run_id"], body["approval_id"], actor, action == "approve")
