# Handover: Meridian Helpdesk Agent

*The document an FDE leaves behind so the customer team can run the system without us.* Placeholders in [brackets] must be filled in by the receiving team.

## 1. What this system is
An internal IT helpdesk assistant. It answers questions from the IT knowledge base and from the ticket system, strictly within each user's permissions.
It can also *request* a comment on a ticket, which only happens after the requesting user approves it.

## 2. Ownership
| Area | Owner | Notes |
|---|---|---|
| Knowledge base content and `manifest.csv` | [IT knowledge manager] | Wrong status/classification in the manifest directly causes stale answers or leaks |
| `security/policy.py` (access rules) | [Security lead] | Every change needs a test and a review |
| Legacy ticket system and its credentials | [Ticketing admin] | The agent must use per-user or least-privilege access |
| Agent code, evals, CI | [Platform team] | |
| Incident response for this system | [On-call engineer] | See section 6 |

## 3. Running it
```bash
pip install numpy
PYTHONPATH=src python -m fde_agent.server        # env: HOST, PORT   (demo login!)
docker build -t meridian-agent . && docker run -p 7860:7860 meridian-agent
```
**Hugging Face Docker Space:** create a Space with SDK "Docker", push this repository, and add this front matter to the top of the Space's `README.md`:
`---`, `title: Meridian Helpdesk Agent`, `sdk: docker`, `app_port: 7860`, `---`. Free Spaces sleep when idle and wake on the next visit; allow ~30 s.
**Render:** a Web Service with the Dockerfile; free instances also sleep when idle.
**Before real use:** replace the demo dropdown with SSO (see `docs/SECURITY_MODEL.md` section 6).

Environment variables: `HOST`, `PORT`, `GEMINI_API_KEY` and `GEMINI_MODEL` (only if the Gemini backend is used).

## 4. Day-to-day tasks
| Task | How | Then |
|---|---|---|
| Add or update a document | Put the file in `data/docs/`, add a row to `manifest.csv` (set `status` and `classification` carefully), mark the old version `deprecated` | `make eval` and read the **ingestion report** (orphans, missing files, duplicates) |
| Retire a document | Set its status to `deprecated` (do not delete it silently) | `make gate` |
| Add a user or role | `data/users.json`, then `security/policy.py` | Add golden questions and attacks for the new role, run `make gate` |
| Add a tool | Implement it in `ToolRuntime` with a policy check and an audit entry; never accept identity as an argument | Add tests and attacks |
| Change the abstain threshold | Run `make sweep`, use the plateau rule | `make gate` |

## 5. What to monitor
The repository does **not** ship a metrics service. These can be computed from the audit log and traces, and should be wired into your monitoring:
| Signal | Where | Why it matters | Suggested alert |
|---|---|---|---|
| Rate of "I couldn't find that" | trace `abstain` events | Knowledge gaps, or a threshold that is too strict | sudden change of more than 2x |
| Denied tool calls per user | audit `decision=denied` | Probing or confusion about permissions | repeated denials for one user |
| Any audit row with `executed=true` and `caller_authorized=false` | audit | A confused-deputy event: this must be **zero** | page immediately |
| Sanitizer findings and quarantined chunks | trace `sanitize` | Someone is writing instructions into documents or tickets | any quarantine |
| Legacy system throttling (HTTP-style 429) and retries | `TicketRepository.retries_used` | The legacy system is saturated | sustained retries |
| Latency p95 | trace `total_ms` | Model calls dominate once a real LLM is used | above your SLO |
| Eval gate result | CI | Quality or security regressed | any failure blocks the release |

## 6. Incidents
- **Suspected data leak:** search the audit log for the user and resources; check for `caller_authorized=false`; disable the affected tool; rotate any exposed credential; add the case to `evals/attacks.py` so it can never recur.
- **Suspected prompt injection in a document:** find the chunk via the sanitizer findings, quarantine the document (set `status=deprecated`), review who edited it, add the pattern *and* a paraphrase to the attack suite.
- **Legacy outage:** the agent returns an error for ticket questions and continues to answer document questions. Do not retry aggressively; the repository already backs off.
- **Bad answers after a content change:** revert the content change, run `make gate`.

## 7. Rollback
Everything is in git; `data/docs` and the manifest are plain files. Revert the commit and redeploy. Pending approval tokens are in memory and are lost on restart (users simply ask again).

## 8. Known limitations (read before promising anything to users)
- Offline answers are extractive; with a real model, answer quality and injection resistance **must be re-measured**.
- Abstention uses a lexical support score; paraphrased questions can be refused wrongly, and some unanswerable questions are answered from loosely related text.
- One attack (pure social engineering text) passes all code-level defences.
- No SSO, no rate limiting, single process, in-memory approvals, audit log is not tamper-evident.
- Ticket permissions are enforced *after* fetching from the legacy system because it cannot express policy; prefer source-side filtering where possible.
- Evaluation sets are small and written by the builder.

## 9. Go-live acceptance checklist
- [ ] `make test` and `make gate` pass on the release commit
- [ ] SSO identity connected; demo dropdown removed
- [ ] Legacy credentials are least-privilege; secrets are not in the repository
- [ ] Audit log shipped to append-only storage
- [ ] Attack suite re-run against the **production model**, results reviewed by security
- [ ] Owners in section 2 filled in; on-call knows section 6
- [ ] Users told what the assistant will refuse and why
