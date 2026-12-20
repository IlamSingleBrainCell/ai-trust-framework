"""Explicit allowlist of built-in module packages. No dynamic imports from TOML."""
from . import (models, engineering, serving, gateway, data, retrieval, storage,
               orchestration, tools, experience, security, validation,
               observability, finops, infrastructure)

MODULES = {module.__name__.split(".")[-1]: module for module in (
    models, engineering, serving, gateway, data, retrieval, storage,
    orchestration, tools, experience, security, validation,
    observability, finops, infrastructure
)}
