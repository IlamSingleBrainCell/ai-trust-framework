FROM node:22-slim AS console
WORKDIR /ui
COPY dashboard/package.json ./
RUN npm install --ignore-scripts --no-audit --omit=dev

FROM python:3.12-slim AS builder
WORKDIR /build
COPY pyproject.toml ./
COPY aitrust/ aitrust/
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir ".[enterprise,operations,centre]"

FROM python:3.12-slim
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=console /ui/node_modules/react/umd/react.production.min.js dashboard/node_modules/react/umd/
COPY --from=console /ui/node_modules/react-dom/umd/react-dom.production.min.js dashboard/node_modules/react-dom/umd/
COPY --from=console /ui/node_modules/oidc-client-ts/dist/browser/oidc-client-ts.min.js dashboard/node_modules/oidc-client-ts/dist/browser/
COPY dashboard/admin.* dashboard/style.css dashboard/
COPY config/enterprise.toml config/default.toml config/container.toml config/strict.toml config/ollama.toml config/knowledge.toml config/agents.toml config/
COPY knowledge/sample.json knowledge/evaluation.json knowledge/
COPY trust/ trust/
COPY workflows/support.toml workflows/
RUN mkdir runtime && chown 10001:10001 runtime
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=4s --start-period=10s --retries=3 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/readyz', timeout=3).close()"]
CMD ["python", "-m", "aitrust", "--config", "config/container.toml", "serve"]
