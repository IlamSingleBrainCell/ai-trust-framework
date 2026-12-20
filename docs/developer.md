# Developer portal and SDKs

Run these commands from a checkout with Python 3.11+ and Node.js 20+. The SDKs ship in the repository. No registry publication is required.

## Launch the isolated sandbox

```sh
python -m pip install '.[developer]'
npm install --prefix developer --ignore-scripts
python -m aitrust.developer
```

Open [the developer portal](http://127.0.0.1:8092/), select a language, run a question and copy the generated example. The [Swagger UI](http://127.0.0.1:8092/docs) and [OpenAPI schema](http://127.0.0.1:8092/openapi.json) describe the local server. The npm step provides the Swagger assets. They are served locally.

The loopback server uses the workspace ID sandbox and fresh engine state per request. It uses fixed local records, skips persistent audit writes and refuses authorization headers, tools and other workspaces. It never calls a hosted model. Use synthetic questions only. Keep this separate process off public networks.

| Question | Expected outcome |
| --- | --- |
| shipping | Answer with delivery citation |
| returns | Answer with the return window |
| zebra | Abstain because no record matches |
| demo-forbidden | Block under the input policy |

## Python

```python
from aitrust.client import Client

client = Client("http://127.0.0.1:8092", "sandbox")
print(client.ask("shipping"))
for event in client.stream("returns"):
    print(event)
```

The synchronous client uses the standard library and a 30-second default socket timeout. Override timeout in the constructor. APIError includes the HTTP status. Transport errors propagate. An incomplete event stream raises EOFError.

## TypeScript and JavaScript

Use `npm install ./sdk/typescript` from this checkout or point npm to the absolute directory from your application. The package contains an ES module and TypeScript declarations. Use a runtime with fetch and TextDecoderStream.

```ts
import { Client } from '@aitrust/client';

const client = new Client('http://127.0.0.1:8092', 'sandbox');
const result = await client.ask('shipping');
console.log(result.sources);
for await (const event of client.stream('shipping')) {
  if (event.type === 'delta') console.log(event.text);
  else console.log(event.result.status);
}
```

Both methods accept an options object with tool and signal. An AbortSignal cancels client consumption. A server operation already underway can still consume quota or complete. Neither client automatically retries requests or follows redirects.

## Connect an enterprise workspace

Use the V1.9 [enterprise service](enterprise.md) and its /openapi.json schema. The original single-tenant /v1/ask endpoint has a different path. Pass a trusted HTTPS base URL, workspace ID and bearer credential to the client. Loopback HTTP is supported for local tests. Keep service credentials on a trusted backend.

```python
import os
from aitrust.client import Client

client = Client(os.environ["AITRUST_URL"], os.environ["AITRUST_WORKSPACE"],
                os.environ["AITRUST_ACCESS_TOKEN"])
print(client.ask("shipping"))
```

| Client operation | POST endpoint | Access |
| --- | --- | --- |
| ask | /v1/{workspace}/ask | user or ask-only service key |
| stream | /v1/{workspace}/stream | Same checks and charge as ask |
| ask or stream with a tool | Same endpoints | operator with an allowed tool |
| start | /v1/{workspace}/start | operator |
| status | /v1/{workspace}/status | reviewer |
| decide | /v1/{workspace}/approve or reject | independent reviewer |

Use separate clients for operators and reviewers. Review the exact pending payload and endpoint before passing a boolean to decide. Python requires the keyword approve. TypeScript takes a boolean third argument. Neither SDK stores credentials in a file. The service checks membership, signed roles, plan entitlements and quotas. Handle 401, 403, 429 and 503 explicitly.

### Streaming contract

POST JSON with question and optional tool. The service executes once and applies output policy to the full result before emitting any answer text. This preserves blocking and redaction guarantees. First text arrives after generation completes. For lower-level clients, consume text/event-stream with fetch or an equivalent POST-capable client. Each event is one JSON data line followed by a blank line.

- A delta carries up to 24 characters of approved text.
- A final done carries the result metadata, including status and trace. Blocked and abstaining responses have no deltas.
- Provider errors return HTTP 503 before the stream starts. Treat a connection closed before done as incomplete.

## Integration templates

- [React component](../examples/integrations/Support.tsx) submits to a same-origin backend. It contains no credentials.
- [Next.js App Router handler](../examples/integrations/route.ts) goes in app/api/support/route.ts. Install the local SDK in the Next.js application.
- [FastAPI handler](../examples/integrations/support.py) runs with `python -m uvicorn examples.integrations.support:app`. Proxy /api/support from the frontend to this process.

Both backend examples target the sandbox. Start it first. Before switching to a hosted workspace, authenticate the application caller, enforce access and quotas, and resolve workspace and credential server-side. Never let browser input determine a privileged destination.

## Plugin catalog

The [catalog](../config/developer.json) selects presets for registered presentation and retrieval adapters. GET /plugins lists the active preset and available choices. To switch to compact, copy the file to config/local-developer.json, set selected to compact and launch `python -m aitrust.developer --plugins config/local-developer.json`. Register custom trusted adapters in Python using Registry.register before constructing Catalog for an embedded application. The sandbox only uses built-in local retrieval and accepts no executable extensions from HTTP.

## Verify

With the sandbox stopped, run `npm install --prefix examples/integrations --ignore-scripts`, then `npm run check --prefix examples/integrations`. Run `python -m unittest discover -s tests -p test_developer.py -v`. Browser tests require Playwright and Google Chrome. CI compiles both TypeScript templates, exercises the Next.js route as a function, calls FastAPI and tests the portal in Chrome.
