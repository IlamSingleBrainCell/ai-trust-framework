# AI Trust Framework

A Python 3.11+ starter for adding evidence-backed answers, read-only tools and release reviews to an existing product. The default demo uses local JSON and returns matching passages verbatim. It makes no model calls and requires no account, installation or API key.

## First run

From the repository root, using Python 3.11 or newer:

```sh
python -m aitrust check
python -m aitrust ask "How long are returns accepted?"
python -m aitrust ask "shipping" --tool lookup
python -m unittest discover -s tests -v
python -m examples.custom
```

The first question should return the 14-day demo policy and source ID `returns`. An unrelated question such as `zebra` returns `abstain`. Source IDs identify retrieved records. They do not establish that a generated answer is true.

## Embed in a product

```python
from aitrust import Engine, load

app = Engine(load())
result = app.run("How long does shipping take?")
if result["status"] == "ok":
    print(result["answer"], result["sources"])
else:
    print("Route to a reviewer", result["trace"])
```

Use one long-lived instance per application worker. To import from another repository, install with `python -m pip install -e .` and pass the absolute project directory to `load(root=...)`. The project owns its data and configuration outside the package.

## Repository guide

| Directory | What to customize |
|---|---|
| aitrust/ | Engine, CLI, HTTP handler, provider registry and release checks |
| config/ | Default settings, provider and container overlays |
| knowledge/ | Replace demo passages with reviewed records |
| trust/ | Five pillars, 30 control IDs and six gate assignments |
| templates/ | Asset inventory, risk register and release evidence |
| examples/ | Working model, search and tool extensions |
| tests/ | Offline tests and mocked provider contract |
| docs/ | [Integration instructions](docs/integration.md), [assurance](docs/assurance.md) and [15-area coverage](docs/coverage.md) |
| scripts/ | Private GitHub publishing helper |
| .github/workflows/ | Python test matrix for pushes and pull requests |

## Serve locally

```sh
export AI_API_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -m aitrust serve
```

Alternatively run `docker compose up --build` with the token exported. Send a request from a client with the same token set:

```sh
curl http://127.0.0.1:8080/v1/ask \
  -H "Authorization: Bearer $AI_API_TOKEN" \
  -H 'Content-Type: application/json' -d '{"question":"shipping"}'
```

The single-threaded HTTP adapter is for local development. Keep the port private. Before production, provide a hardened web server, TLS, identity and tenant controls, rate limiting, shared quotas, redaction and incident response. Only use reviewed, non-sensitive demo data until these controls exist.

## Release review

Copy `templates/evidence.json` to the ignored runtime directory, fill in the release identifier and record assessments. Run the gate from the repository root:

```sh
mkdir -p runtime
cp templates/evidence.json runtime/evidence.json
python -m aitrust gate runtime/evidence.json --release v0.1.0
```

An untouched template deliberately fails. A valid release ID with incomplete assessments produces blocking control IDs. CI runs tests only. Wire the gate to your protected release process using evidence from a trusted source.

## Distribution

This is an initial private starter. No open-source license has been selected. Review dependencies and distribution rights before sharing commercially.
