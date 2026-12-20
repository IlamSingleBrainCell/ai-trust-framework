# Knowledge and memory in 1.2

Use the indexed profile for a single approved corpus per tenant. Existing keyword and Jaccard profiles continue reading their files directly. The indexed demo uses the standard library, an offline word-hashing encoder and SQLite. It requires no credentials.

## First run

Run from the checkout root. Ingestion writes under the ignored runtime directory. Pass the same configuration file to all commands.

```sh
python -m aitrust --config config/knowledge.toml ingest
python -m aitrust --config config/knowledge.toml check
python -m aitrust --config config/knowledge.toml ask "shipping" --session case1
python -m aitrust --config config/knowledge.toml ask "what about it?" --session case1
python -m aitrust --config config/knowledge.toml forget case1
python -m aitrust --config config/knowledge.toml evaluate
python -m aitrust --config config/knowledge.toml modules
```

The shipping result should include the delivery record, chunk 1 and the source digest. References describe passages retrieved for the model. Reviewers must still check whether those passages support the generated claims.

## Bring your own data

Copy [the indexed profile](../config/knowledge.toml) to config/local.toml. Set retrieval.source to a reviewed file such as knowledge/private/policies.docx. Select a unique knowledge.tenant for every customer or project. Use lowercase letters, numbers, underscores and hyphens, starting with a letter or number. Choose a distinct operations.audit path for each tenant. Keep source and audit files outside the index directory.

| Format | Reader behaviour |
|---|---|
| JSON or JSONL | Record array or one object per line with unique string id and nonempty text |
| CSV | UTF-8 header with id and text columns |
| TXT or Markdown | UTF-8 body as text |
| HTML | Visible text approximation excluding script, style, template and noscript tags |
| PDF | Selectable text by page using pypdf. Scanned images require prior OCR |
| Word | DOCX paragraphs followed by table rows using python-docx. Convert legacy DOC first |

For Word and PDF run `python -m pip install '.[documents]'`. Only parse trusted inputs, especially compressed documents. Use a separate sandbox for untrusted uploads. The reader normalizes Unicode and whitespace. Limits are 16 MiB per source, 10,000 chunks, 32,000 characters per chunk and four million vector components per build. Keep one writer per tenant.

## Configure search

| Setting under knowledge | Meaning |
|---|---|
| chunker | words uses a sliding window. sentences prefers punctuation within that window |
| chunk_words and overlap | Maximum words and repeated context. Overlap can be zero and must be smaller than the window |
| mode | keyword uses query term coverage, semantic uses cosine similarity, hybrid averages both |
| embedding | hash is deterministic word overlap with possible collisions. ollama uses a trained embedding model |
| dimensions | Must match the embedding model output exactly |
| min_score | Floating-point threshold before reranking, e.g. 0.25 |
| rerank | Boost exact phrases and term overlap among qualifying candidates |
| max_age_hours | Maximum time since indexing. Check source publication dates separately |
| backend | sqlite, pgvector, qdrant or chroma |

The dense candidate pool holds up to five times retrieval.top_k. Exact local SQLite search scans all vectors. Keyword mode skips embedding calls entirely. In indexed mode min_score replaces retrieval.min_matches. Rebuild after changing source, embedding, chunker, search mode or backend. A failed ingestion keeps the previous manifest, but a modified source blocks reads until a successful rebuild.

### Trained embeddings

To enable semantic search, run an approved Ollama embedding model. In the existing knowledge section set embedding to "ollama", embedding_model to the installed model name, dimensions to its actual output dimension and embedding_url to the approved /api/embed endpoint. The default URL uses loopback. The embedding provider receives chunk text during indexing and search terms during retrieval, independent of the chat gateway. Model-call budgets and chat usage reports exclude embedding requests. Only enable approved data flows. Pin the model revision outside this framework.

### Optional stores

| Choice | Setup |
|---|---|
| SQLite | Default file-backed vectors and optional conversation history |
| PostgreSQL with pgvector | Install `.[postgres]`, provision the vector extension and set AITRUST_POSTGRES_DSN. The application creates aitrust_vectors if needed and queries by snapshot scope |
| Qdrant | Install `.[qdrant]` for embedded local storage. Use one process per storage directory |
| ChromaDB | Install `.[chroma]` for local persistent collections |
| Redis | Install `.[redis]`, set AITRUST_REDIS_URL and select memory = "redis" |

Use `python -m pip install '.[postgres,redis]'` for a combined example. Store connection secrets in the process environment. The optional stores need their own access controls. All vector backends require the local source and active manifest. These contain plaintext. Mount persistent private storage with restricted access and encryption appropriate to the data. The default image contains the standard-library profile only.

## Memory and isolation

Memory is off in the default profile. recent uses process memory, sqlite persists locally and redis persists until expiry. Set turns and ttl_seconds to bound history. Only successful non-tool answers with an explicit session are saved. Expiry prevents history reads. Expired SQLite rows are removed on a later append. Use forget for targeted deletion. If persistence fails after an answer, the response includes memory_saved=false.

```python
from aitrust import Engine, load

engine = Engine(load("config/knowledge.toml"))
engine.check()
result = engine.run("shipping", session="case1")
turns = engine.memory.history("case1")
engine.memory.forget("case1")
```

The engine can repeat retrieval for simple follow-ups such as "what about it?" when the current query has no evidence. It rechecks the last question against input policy. Full conversation histories are never appended automatically to model prompts. Authorize tenant and session in the host application before invoking the SDK. The demo HTTP server rejects tenant and session fields. It binds to a single configured corpus. Namespace separation is logical, with no identity provider or database row-level access enforcement. Give each deployment only the data and credentials it needs.

## Trust Centre and maintenance

Each build publishes a fresh namespace by atomically replacing active.json after writing vectors. The manifest tracks the source digest, index settings, timestamp and chunks. The profile fingerprint includes that manifest and configuration. Recheck release evidence on upgrade and after each ingest. A missing, changed or expired index blocks retrieval. The manifest does not authenticate the database contents. Restrict write access to both.

Old vector snapshots are retained. After verifying a replacement, retire superseded SQLite files, collections or scoped pgvector rows under your retention policy. Forget removes conversation history for one session only. Backups, source documents and vector snapshots require separate retention controls.

## Extension contracts

Before constructing Engine, register a callable under registry.embeddings[name] taking a list of strings and knowledge settings, returning one finite, nonzero vector per string. A registry.vector_stores[name] factory receives a directory, unique snapshot namespace and dimension count. Implement put(vectors) and search(vector, limit) returning ordinal and similarity pairs. A registry.memories[name] factory receives knowledge settings and implements append(session, question, answer), history(session) and forget(session). Use only trusted extensions.

## Verification

Run `python -m unittest discover -s tests -v`. The optional CI job installs extras, exercises embedded Qdrant and Chroma, and uses disposable PostgreSQL/pgvector and Redis services. Set AITRUST_SERVICE_TESTS=1 only with isolated test databases. The job creates an extension and writes test data. The Ollama transport test uses a simulated response.
