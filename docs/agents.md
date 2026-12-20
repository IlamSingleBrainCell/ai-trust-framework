# Agent workflows and reviewed connectors

## Run the offline example

From the project root, use Python 3.11 or newer. No external service is required.

```sh
python -m aitrust --config config/agents.toml check
python -m aitrust --config config/agents.toml workflow start shipping --actor operator
```

The support plan passes a question through three local agents. Research invokes the existing Engine with its retrieval, policy, model and audit settings. Review checks that a nonempty draft has source IDs. Compose formats the response. A missing source or blocked input stops the plan. The review step cannot determine factual correctness on its own.

The default plan never calls an enterprise connector. If you enable managed models or remote embeddings, the existing Engine can still send requests to those configured providers. The approval mechanism described below covers explicit workflow connectors.

## Build a workflow

Copy [the support plan](../workflows/support.toml) to workflows/local.toml and [the overlay](../config/agents.toml) to config/local.toml. Point workflow.plan to the new file. Names use lowercase letters, digits, hyphens and underscores. The first character must be a letter or digit. Only names in workflow.allowed can run.

Each step has a unique id, a registered agent name and an ordered list of inputs. Inputs refer to question or earlier steps. Multiple inputs are joined with a newline. The runner executes steps in declaration order with a maximum of 64 and no loops. Independent branches can feed a common later step. Execution is sequential. The final step supplies the response.

```python
from aitrust import Engine, Registry, Workflow, load

cfg = load("config/agents.toml")
registry = Registry()
registry.agents["format"] = lambda engine, text: "Draft for review\n" + text
cfg["workflow"]["allowed"].append("format")
cfg["workflow"]["definition"]["steps"][-1]["agent"] = "format"
runner = Workflow(Engine(cfg, registry))
print(runner.start("shipping", actor="operator"))
```

Registered Python agents run with application privileges. Use reviewed, side-effect-free functions only. Bind trusted implementation versions to your code release. A model cannot select a connector, endpoint or executable module from its answer.

### Optional graph runtime

Install `python -m pip install '.[agents]'` and set runtime = "langgraph" in the workflow section. LangGraph executes the bounded step loop using the same local journal and approval boundaries. The native runner remains the default. Both interfaces are synchronous. Use a worker thread when calling from an async host.

## Configure enterprise integrations

See [enterprise.example.toml](../workflows/enterprise.example.toml). Its example.invalid URLs deliberately need replacement. Copy only the destinations you intend to use and list the exact connector names in workflow.allowed. Connector definitions are independent from the legacy tool list. Set credentials in the process environment. Review every endpoint and credential scope. HTTPS is required outside loopback. No connector performs automatic retry.

| Kind | Supported contract |
|---|---|
| mcp | [Streamable HTTP](https://github.com/modelcontextprotocol/python-sdk), one named tool, one string argument and text result. Requires the agents extra |
| a2a | [A2A 1.0](https://a2a-protocol.org/latest/specification/) HTTP POST to /message:send with an immediate agent text message. Deferred tasks and streaming need another adapter |
| openapi | [OpenAPI 3](https://spec.openapis.org/oas/v3.1.0.html) JSON specification beside the plan. Select one operationId for a fixed path with one string query parameter on GET or one string JSON field on POST. The operator provides the server URL. References, path variables and full schema validation are outside this subset |
| webhook | POST a JSON object containing text and event_id to an approved endpoint such as an n8n webhook. Accepts a JSON or empty response |

OpenAPI GET puts the payload in the URL. Keep sensitive data out of GET requests. The HTTP connectors cap response reads at 64 KiB. MCP tool text and agent results must pass the output policy. The MCP SDK handles transport framing. Review server response limits independently. Set timeout_seconds between 1 and 120. For ordinary HTTP it is a socket timeout. An external timeout may occur after a side effect.

## Review, resume and reject

An external step returns pending and a preview containing the destination, operation, exact input text, configuration fingerprint, expiry and approval ID. No connector request is made until approval. The trusted operator must review the payload and operation first.

```sh
python -m aitrust --config config/local.toml workflow status RUN_ID
python -m aitrust --config config/local.toml workflow approve RUN_ID APPROVAL_ID --reviewer reviewer1
# Alternatively, stop a pending step
python -m aitrust --config config/local.toml workflow reject RUN_ID APPROVAL_ID --reviewer reviewer1
```

A different reviewer identifier is required. The offline CLI trusts labels supplied by its operator. It cannot authenticate a human. For production, authorize the tenant, run owner and reviewer through an identity service before invoking the SDK. Do not expose the journal or CLI directly to end users. The offline HTTP demo has no workflow execution endpoint. The [secure profile](security.md) supports authenticated CLI and HTTP workflows.

Each external step needs a fresh decision. Config changes, an expired approval or a changed knowledge fingerprint prevent dispatch. A conditional SQLite update claims each approval once before sending. HTTP operations carry an Idempotency-Key and A2A uses the approval ID as the message ID. Remote services may ignore these values. MCP does not guarantee deduplication. A failed dispatch is marked uncertain. A crash can leave dispatching or running. Reconcile remote effects manually before starting another run. There is no automatic replay of in-flight actions.

The command exits with 0 on completion, 3 while waiting for approval, 1 for other workflow outcomes and 2 for invalid CLI inputs. A blocked output after dispatch does not undo a remote action.

## Evidence and privacy

The release fingerprint covers the resolved plan, selected OpenAPI binding, allowed agents, operational limits and knowledge configuration. Recreate approval evidence when upgrading. The offline journal stores plaintext inputs, intermediate outputs and approval previews in runtime/workflows.sqlite. The events table records transitions, timestamps and actor labels. Use a restricted path, retention policy and separate deployment per trust boundary. Protect SQLite files and backups. Tenant scope is a logical partition. Secrets stay in environment variables and must never be included in plans or input text.

Engine call quotas are per process. A new CLI command starts a fresh engine. The workflow has separate limits on total steps and external calls. Use centrally enforced budgets for multiple workers.

## Tests

Run `python -m unittest discover -s tests -p test_agents.py -v`. The optional CI job installs LangGraph and the MCP SDK and uses a real loopback FastMCP server. Other HTTP connectors use controlled local fixtures. No enterprise system is contacted by these tests.
