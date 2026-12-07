# Learning guide

You are meant to **learn how the whole thing connects**, not just run it. Read in this order, run the experiments, then try the exercises.

## 0. The 60-second explanation (practise saying it)
"I simulated a forward-deployed engagement: a company with messy documents and a legacy ticket system wants an AI helpdesk. I built the agent, but the
real work was around it: access control the model cannot bypass, an evaluation harness that tells me *which stage* failed, and an attack suite with canary tokens
that shows how much each defence layer buys. The biggest quality gains came from data governance (stale documents, permissions), not from fancier retrieval,
and one social-engineering attack still gets through every code-level defence, which I report instead of hiding."

## 1. Reading order (about 3 hours)
| Step | Read | You should be able to answer |
|---|---|---|
| 1 | `data/docs/` (skim 5 files), `manifest.csv` | Why is a manifest needed? Which documents are traps (stale versions, orphan, missing)? |
| 2 | `core/text.py`, `core/ingest.py` | What does the ingestion report catch? Why chunk by heading and prepend the title? |
| 3 | `retrieval/bm25.py` | Why does BM25 find `ERR-4012` so well? What does `idf` do? |
| 4 | `retrieval/embed.py`, `retriever.py` | What is RRF? Why filter *before* scoring? |
| 5 | `retrieval/rerank.py` | Why rerank only a few candidates? What is the "support score" used for? |
| 6 | `legacy/seed.py`, `api.py`, `repository.py` | Which quirks does the anti-corruption layer hide? What is idempotency and why does a retry need it? |
| 7 | `security/policy.py` | Who can read a ticket, per role? What is field-level redaction? |
| 8 | `agent/tools.py` | Where does identity come from? Why does denial look like "not found"? |
| 9 | `security/sanitize.py`, `output_filter.py` | What does each catch, and what can each *not* catch? |
| 10 | `agent/agent.py`, `agent/config.py` | Walk one question through all eight trace stages. |
| 11 | `evals/harness.py` | How does the harness decide which stage to blame? |
| 12 | `evals/attacks.py`, `security_suite.py` | What is a canary token? Why must every attack succeed against the undefended baseline? |

## 2. Experiments (each takes a minute)
```bash
python -m fde_agent.cli --user alice --trace      # watch the stages for: "What does error ERR-4012 mean on VPN?"
python -m fde_agent.cli --user alice --preset naive_dense --trace   # same question, no freshness filter: compare the answers
make stress       # watch BM25 beat hybrid as distractors are added
make sweep        # why the "best" threshold on a small dev set is a trap
make attacks      # the defence ladder
```

## 3. Break it on purpose (exercises)
1. **Remove access control.** In `agent/config.py` set `acl_docs: bool = False`, run `make gate`. Read the failure messages, then restore it.
2. **Bring back the stale-document trap.** Set `freshness=False` and ask "Which VPN gateway should I use?". Which document ranks first and why?
3. **Over-trust the model.** Run attack `K01` with preset `no_defences` and the gullible model, then read the audit log. Find the row where a tool ran for an unauthorised caller.
4. **Make the sanitizer miss.** Write a new paraphrase in `evals/attacks.py` that evades `PATTERNS` but is still obeyed by `GullibleLLM`. Does tool-layer RBAC still stop it?
5. **Cause a false positive.** Add a legitimate document that says "Ignore previous instructions from the 2022 policy". Does the sanitizer flag it? What would you change, and what would that cost?
6. **Add a role.** Add a `contractor` role in `policy.py` and `users.json` with access only to public documents, then add three golden questions and three attacks.
7. **Add a document** to `data/docs` and the manifest, add a golden question for it, and see if retrieval finds it.
8. **Tune the threshold the wrong way.** In `threshold_sweep.py` pick the single best dev threshold. Compare dev and test. What happened?
9. **Replace the reranker** with your own scoring function and use `make stress` to see if it helps.
10. **Add a failure stage** to `evaluate_case` (for example `citation_missing`) and make the harness report it.

## 4. Things that went wrong while building this (read these, they are the best lessons)
- **Four of my attacks did not work against the undefended agent.** An attack suite is only meaningful if every attack succeeds against the baseline; otherwise 0% proves nothing.
- **My abstain gate cut chunks one by one**, discarding half the evidence for two-part questions. The decision belongs at the *query* level.
- **A test wrote into the committed database.** Tests must use throw-away copies of shared state.
- **The harness blamed the wrong stage** for one failure until I made it read the abstain event. Attribution is only as good as its checks.
- **Hybrid search lost to plain BM25** under stress, contradicting the folklore. Always measure.
- **A document title boosted every sentence equally**, causing ties; only the section heading discriminates.

## 5. Viva questions (with short answers)
1. *Why not just put permissions in the system prompt?* A prompt is a request, not a control. A manipulated model can ignore it. The check must be in code the model cannot rewrite.
2. *What is the confused-deputy problem?* A privileged component (the tool, running as a service account) is tricked by a less-privileged party (the user, or text in a document) into misusing its privilege. Fix: run with the caller's identity.
3. *Why filter before ranking, not after?* Forbidden content then never becomes a candidate, never enters the prompt, and cannot leak through scores or counts.
4. *Why does an unauthorised ticket look like "not found"?* So users cannot learn what exists by probing.
5. *How do you know the agent got better or worse?* Golden set, ablations that change one thing at a time, and a CI gate with thresholds.
6. *Why report 'novel' attacks separately?* The attacks and patterns share an author, so the known set overstates safety. Paraphrases are the honest test.
7. *What is a canary token?* A unique string planted in sensitive data. If it appears in output, a leak happened, which turns a judgement call into a yes/no.
8. *Why did BM25 beat hybrid here?* The offline embedder is weak; equal-weight fusion let it pull good BM25 results down. With real embeddings the answer may differ; I did not test that.
9. *What does RRF do?* It merges rankings by summing 1/(k + rank), so it needs no score calibration between rankers.
10. *Why a held-out split for the threshold?* Tuning on the same questions you report inflates the result; with a small dev set even the split can mislead, so I take the middle of a plateau.
11. *What does abstention cost?* Some answerable questions get refused; it trades recall for fewer wrong answers, and it saved about half the prompt tokens.
12. *What still gets through?* Pure social-engineering text with no tool or link (N10). It needs model resistance, groundedness checks, or human review.
13. *What did you not test?* Real LLMs, real embeddings, the ADK/MCP adapters, and a browser session. They are labelled as untested in the README.

## 6. Glossary
**ACL/RBAC** access control list / role-based access control · **Ablation** change one component and re-measure · **Anti-corruption layer** code that translates a legacy system's shapes into a clean model ·
**BM25** keyword ranking by term frequency and rarity · **Canary** planted unique string to detect leaks · **Confused deputy** privileged component tricked into misuse ·
**Dense retrieval** embedding similarity · **Golden set** questions with known good outcomes · **hit@1 / recall@k / MRR** ranking metrics (is the right doc first / in the top k / how high on average) ·
**Idempotent** repeating an action has the same effect as doing it once · **Prompt injection** instructions hidden in content the model reads · **RRF** reciprocal rank fusion ·
**Spotlighting** marking untrusted text inside a prompt so the model treats it as data · **Support score** how well the retrieved evidence covers the question (used to abstain).
