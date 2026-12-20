#!/bin/bash
set -euo pipefail
export GRAFANA_PASSWORD="$(openssl rand -hex 18)"
export AI_API_TOKEN="$(openssl rand -hex 24)"
python -m aitrust --config config/operations.toml serve &
api=$!
cleanup() {
  kill "$api" || true
  docker compose -f monitoring/compose.yaml down -v
}
trap cleanup EXIT
docker compose -f monitoring/compose.yaml up -d
curl -fsS -H "Authorization: Bearer $AI_API_TOKEN" -d '{"question":"shipping"}' http://127.0.0.1:8080/v1/ask
curl --retry 35 --retry-delay 1 --retry-all-errors -fsS -u "admin:$GRAFANA_PASSWORD" \
  http://127.0.0.1:3000/api/dashboards/uid/aitrust-ops > runtime/dashboard.json
python - <<'PY'
import json
import time
from urllib.parse import urlencode
from urllib.request import urlopen


def query(expr):
    url = "http://127.0.0.1:9090/api/v1/query?" + urlencode({"query": expr})
    with urlopen(url, timeout=5) as response:
        return json.load(response)["data"]["result"]


for _ in range(30):
    if query('aitrust_requests_total{status="ok"}'):
        break
    time.sleep(1)
else:
    raise RuntimeError("Prometheus did not scrape the request counter")
panels = json.load(open("runtime/dashboard.json"))["dashboard"]["panels"]
assert len(panels) == 8
for panel in panels:
    query(panel["targets"][0]["expr"])
PY
