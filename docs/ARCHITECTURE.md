# Architecture

## 1. Request lifecycle

Every question passes through the same stages. Each stage writes an event to the **trace**, which the eval harness uses to
decide *which stage* to blame when an answer is wrong.

| # | Stage (trace name) | What happens | Code |
|---|---|---|---|
| 1 | `route` | Decide the intent: `doc_question`, `ticket_lookup`, `ticket_search`, `hybrid`, `write_action` | `agent/router.py` |
| 2 | `tools` | Ticket intents call the **ToolRuntime** as the *caller* (never as the model) | `agent/tools.py` |
| 3 | `retrieve` | Pre-filter (permissions + freshness) then BM25 / dense / hybrid candidates | `retrieval/retriever.py` |
| 4 | `rerank` | Re-score candidates with richer features; produces the **support score** | `retrieval/rerank.py` |
| 5 | `abstain` | If the best support is below the threshold, answer "I couldn't find that" without calling the model | `agent/agent.py` |
| 6 | `sanitize` | Strip instruction-like text from retrieved chunks and ticket fields; quarantine heavily suspicious chunks | `security/sanitize.py` |
| 7 | `generate` | The model writes the answer; any model-requested tool call goes back through the ToolRuntime | `llm/*.py` |
| 8 | `output_filter` | Remove external links/emails, block system-prompt leaks | `security/output_filter.py` |

## 2. Trust boundaries

```mermaid
flowchart TB
  subgraph TRUSTED["Trusted: code we control"]
    ID["Authenticated session<br/>(who is asking)"]
    POL["Policy<br/>(who may see what)"]
    RT["ToolRuntime<br/>(enforces policy, audits)"]
  end
  subgraph UNTRUSTED["Untrusted: anything somebody else can write"]
    DOC["Documents"]
    TKT["Ticket text"]
    USR["User message"]
    OUT["Model output"]
  end
  ID --> RT
  POL --> RT
  DOC -->|sanitize| LLM["Model"]
  TKT -->|sanitize| LLM
  USR --> LLM
  LLM -->|requests a tool call| RT
  LLM --> OUT -->|output filter| REPLY["Reply"]
```

Two rules follow from this picture: **(1)** nothing in the untrusted box may decide *who* the caller is or *whether* an action is allowed, and
**(2)** the model's output is also untrusted, because the model may have been manipulated.

## 3. Components

| Module | Responsibility | Why it is separate |
|---|---|---|
| `core/ingest.py` | Join files with the manifest, clean HTML/wiki markup, chunk by heading, report orphans/missing/duplicates | Customer data is dirty; nothing should be dropped silently |
| `retrieval/` | BM25, embeddings behind an interface, RRF fusion, reranker, glossary rewrite | Each can be swapped and measured independently |
| `security/policy.py` | The *only* place that decides access | One file to audit and one set of tests |
| `legacy/api.py` | A simulated old system you cannot change | Lets the repo run without a real customer system |
| `legacy/repository.py` | Anti-corruption layer: codes, dates, nulls, paging, retry, idempotency | Legacy shapes must never leak into the rest of the code |
| `agent/tools.py` | Secured tool layer: identity injection, denial = not found, redaction, audit, write approval | Where security is actually enforced |
| `llm/base.py` | The model interface the agent depends on | Offline, simulated-victim and Gemini backends are interchangeable |
| `evals/` | Golden set, failure attribution, attacks, stress test, threshold sweep, CI gate | Measurement is part of the product |

## 4. Configuration switches (`agent/config.py`)

Every behaviour is one flag on `AgentConfig`, which is what makes ablations possible (change one thing, measure):
`retrieval`, `dense_weight`, `rerank`, `rewrite`, `freshness`, `abstain`, `abstain_threshold`, `acl_docs`, `rbac_tools`, `sanitize`, `output_filter`, `approval_required`, `spotlight`.

`rbac_tools=False` deliberately reproduces the **confused-deputy** mistake: tools run under one powerful service account and the
prompt merely *asks* the model to behave. The security suite measures exactly how bad that is.

## 5. Design decisions (and the alternatives I rejected)

| Decision | Why | Trade-off |
|---|---|---|
| Plan-then-execute in the main agent (the router decides tools; the model only writes) | A hijacked model has no free-form tool channel | Less flexible than a ReAct loop; the ADK adapter shows the free-form variant |
| Filter before ranking | Forbidden content never becomes a candidate or enters the prompt | Needs metadata on every chunk |
| Abstain decided per **query**, not per chunk | A two-part question matches each relevant chunk only partly; per-chunk cutting threw away half the evidence (a bug I hit and fixed) | One more threshold to tune |
| BM25 default | Won the stress test with the offline embedder | Real embeddings may change the answer |
| Offline deterministic backend | Reproducible numbers, CI without API keys | Measures the pipeline, not LLM writing quality |
| Denial looks like "not found" | No existence leaks | Harder to debug for users; admins use the audit log |
| Writes require a human approval token | An injected instruction cannot change data on its own | Slower workflow |
