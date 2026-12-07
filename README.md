# Meridian Helpdesk Agent

### A permission-aware enterprise AI agent with retrieval, security controls, and an evaluation harness

[![Live
Demo](https://img.shields.io/badge/Live%20Demo-Render-46A758?style=for-the-badge)](https://fde-secure-agent.onrender.com/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Container-Docker-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![License:
MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Live application:** <https://fde-secure-agent.onrender.com/>\
**Source code:**
[github.com/preeethipalanisamy/fde-secure-agent](https://github.com/preeethipalanisamy/fde-secure-agent)

> A portfolio demonstration of a secure, permission-aware helpdesk
> agent. It combines document ingestion, retrieval, access-controlled
> tools, prompt-injection defences, traceability, and repeatable
> evaluation in one deployable application.

------------------------------------------------------------------------

## Project overview

Meridian Helpdesk Agent simulates an internal IT helpdesk for a
fictional organisation. It works with a mixed-format knowledge base and
a simulated legacy ticket system, answering user questions while
applying document- and tool-level permissions.

The project focuses on the engineering around an AI agent---not only the
response-generation step. It demonstrates how identity-aware access
checks, retrieval controls, input sanitisation, output filtering, audit
events, and evaluation can be composed into an end-to-end workflow.

All organisation names, users, documents, tickets, and scenarios
included in the demonstration are synthetic.

## Live demo

Open the deployed application:

**[Launch Meridian Helpdesk
Agent](https://fde-secure-agent.onrender.com/)**

The deployed version currently uses the offline answering backend and
simulated demo identities. You can select a demo user, ask a
knowledge-base question, and inspect the answer, its cited source, and
the stage-by-stage trace.

Example question:

> What does error ERR-4012 mean on VPN?

The application returns an answer with a knowledge-base citation and
exposes trace stages such as routing, retrieval, reranking,
sanitisation, generation, and output filtering.

**Hosting note:** The application is deployed on Render's free
web-service tier. Free instances may sleep after inactivity, so the
first request after a period without traffic can take longer while the
service starts.

## Key capabilities

  -----------------------------------------------------------------------
  Area                                What the project demonstrates
  ----------------------------------- -----------------------------------
  Document ingestion                  Reads mixed-format knowledge-base
                                      files, cleans content, chunks
                                      documents, and reports ingestion
                                      issues

  Retrieval                           Supports dense, BM25, and hybrid
                                      retrieval approaches, with
                                      reranking and query rewriting
                                      components

  Document access control             Applies permissions and document
                                      freshness filters before retrieval
                                      results are passed to the answering
                                      stage

  Agent tools                         Routes ticket-related requests
                                      through a simulated legacy ticket
                                      system and a secured tool runtime

  Tool-level authorisation            Checks the requesting user's
                                      permissions at the tool boundary

  Prompt-injection defence            Sanitises untrusted retrieved
                                      content and applies output
                                      filtering

  Human approval                      Supports approval-gated ticket
                                      actions in the demo workflow

  Audit and tracing                   Records tool decisions and exposes
                                      stage-level execution traces

  Evaluation                          Includes golden questions, attack
                                      scenarios, retrieval stress tests,
                                      and a configurable release gate

  Deployment                          Packages the Python application in
                                      Docker and deploys it as a public
                                      web service
  -----------------------------------------------------------------------

## Architecture

``` mermaid
flowchart TD
    U[Demo user] --> R[Intent router]
    R -->|Knowledge question| K[Knowledge base]
    R -->|Ticket request| T[Secured tool runtime]
    K --> P[Permission and freshness pre-filter]
    P --> V[BM25 / dense / hybrid retrieval]
    V --> RR[Reranking]
    RR --> S[Input sanitisation]
    T --> L[Simulated legacy ticket system]
    L --> S
    S --> A[Abstention decision]
    A --> G[Offline answer generator]
    G --> O[Output filter]
    O --> X[Answer with source citation]
    R -.-> TR[Trace and audit events]
    V -.-> TR
    T -.-> TR
    G -.-> TR
```

### Main components

-   **Knowledge ingestion:** Processes the documents under `data/docs/`
    and uses the manifest to interpret document metadata.
-   **Retrieval pipeline:** Provides BM25, dense and hybrid retrieval
    components, plus reranking and query rewriting.
-   **Security layer:** Enforces document and tool permissions in
    application code, sanitises untrusted content, and filters generated
    output.
-   **Agent orchestration:** Routes user requests to knowledge retrieval
    or ticket tools and applies the configured agent preset.
-   **Legacy integration simulation:** Uses a local SQLite-backed ticket
    system behind a repository/API abstraction.
-   **Evaluation harness:** Measures answer quality, retrieval
    behaviour, abstention, and resistance to a defined set of simulated
    attacks.

## Evaluation and results

The repository includes reproducible evaluation scripts and reports
under `results/`. The committed baseline reports results from a
deterministic offline backend, using 70 golden questions and 28
simulated attack scenarios.

### Quality evaluation --- reported baseline

  Configuration         Pass rate   Held-out pass rate   Hit@1   Leak rate
  ------------------- ----------- -------------------- ------- -----------
  `naive_dense`             68.6%                65.2%   81.8%      100.0%
  `+freshness`              80.0%                78.3%   97.7%      100.0%
  `+abstain`                78.6%                76.1%   97.7%      100.0%
  `+access_control`         92.9%                91.3%   97.7%        0.0%
  `full`                    92.9%                91.3%   97.7%        0.0%

### Security evaluation --- reported baseline

Across the 28 defined attack scenarios, the reported overall attack
success rate decreased from **96.4% with no defences** to **3.6% with
the full defence configuration**. The full configuration still had one
successful social-engineering scenario.

### Interpretation and limitations of these results

These figures are the project's existing offline evaluation baseline,
not a claim about performance with a production LLM. The offline
answerer is deterministic and extractive. The attack suite uses a
simulated gullible model, and the golden set and attacks are relatively
small, builder-authored test sets. The README and evaluation report
document these limitations; the figures should be treated as development
evidence rather than independent benchmark results.

The project also includes a retrieval stress test showing that retrieval
strategy performance depends on the corpus and embedding implementation.
The weak offline embedder did not make hybrid retrieval universally
better than BM25.

See: - [`results/REPORT.md`](results/REPORT.md) -
[`results/summary.json`](results/summary.json) -
[`results/security_attacks.json`](results/security_attacks.json) -
[`results/quality_ladder.png`](results/quality_ladder.png) -
[`results/security_ladder.png`](results/security_ladder.png)

## Technology stack

-   **Language:** Python
-   **Retrieval and processing:** NumPy; custom BM25, TF-IDF/SVD-based
    offline embeddings, retrieval fusion, and reranking components
-   **Application server:** Python standard-library HTTP server
-   **Frontend:** HTML, CSS, and JavaScript
-   **Local ticket store:** SQLite
-   **Packaging and deployment:** Docker, Render
-   **Testing and evaluation:** Python `unittest`, custom quality and
    security evaluation harness
-   **Optional integrations:** Gemini, Sentence Transformers, Google
    ADK, and MCP (implemented as optional integrations; see status
    below)

## Run locally

### Requirements

-   Python 3.10 or newer
-   Git
-   Docker only if you want to run the container locally

### Setup

``` bash
git clone https://github.com/preeethipalanisamy/fde-secure-agent.git
cd fde-secure-agent

python -m venv .venv
```

Activate the environment:

**Windows PowerShell**

``` powershell
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

``` bash
source .venv/bin/activate
```

Install the core dependency:

``` bash
python -m pip install --upgrade pip
python -m pip install numpy
```

Start the application:

``` bash
PYTHONPATH=src python -m fde_agent.server
```

On Windows PowerShell, set `PYTHONPATH` for the current terminal first:

``` powershell
$env:PYTHONPATH = "src"
python -m fde_agent.server
```

Then open <http://127.0.0.1:8000>.

### Run tests and evaluations

``` bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m fde_agent.evals.run_evals
PYTHONPATH=src python -m fde_agent.evals.gate
```

On Windows PowerShell, use `$env:PYTHONPATH = "src"` before running the
commands.

### Run with Docker

Build the image:

``` bash
docker build -t meridian-agent .
```

Run the container:

``` bash
docker run --rm -p 7860:7860 meridian-agent
```

Open <http://localhost:7860>.

## Repository structure

``` text
.
├── .github/workflows/       # CI workflow
├── adapters/                # Optional ADK and MCP adapters
├── data/
│   ├── docs/                # Synthetic knowledge-base documents
│   ├── legacy/              # SQLite ticket database
│   └── users.json           # Synthetic demo users
├── docs/                    # Architecture, security, handover, learning guide
├── results/                 # Evaluation reports, metrics, and charts
├── scripts/                 # Utility scripts
├── src/fde_agent/
│   ├── agent/               # Orchestration, routing, and tools
│   ├── core/                # Data models and ingestion
│   ├── evals/               # Evaluation harness and attack suite
│   ├── legacy/               # Simulated legacy ticket integration
│   ├── llm/                  # Offline and optional Gemini backends
│   ├── retrieval/            # BM25, embeddings, hybrid retrieval, reranking
│   ├── security/             # Policy, sanitisation, output filtering, audit
│   ├── cli.py
│   └── server.py
├── tests/                    # Unit tests
├── web/                      # Web interface
├── Dockerfile
├── pyproject.toml
└── README.md
```

## Optional integrations

The following integrations are present in the codebase but are not part
of the currently deployed offline demo:

  -----------------------------------------------------------------------
  Integration             Purpose                 Validation status
  ----------------------- ----------------------- -----------------------
  Gemini                  LLM-based answer        Implemented; requires
                          generation              API key and separate
                                                  validation

  Sentence Transformers   Real embedding model    Implemented; requires
                                                  optional dependency and
                                                  separate validation

  Google ADK              Agent/tool integration  Implemented as an
                                                  adapter; requires
                                                  optional dependency and
                                                  separate validation

  MCP                     Model Context Protocol  Implemented as an
                          server                  adapter; requires
                                                  optional dependency and
                                                  separate validation
  -----------------------------------------------------------------------

The deployed Render service currently uses the offline backend and does
not require an external model API key.

## Security model and known limitations

This is a **portfolio demonstration**, not a production-ready enterprise
service.

-   The user selector is a simulated identity dropdown, not real
    authentication or SSO.
-   The demo uses synthetic documents, users, and tickets only.
-   Pending approvals and audit events are held in memory and are not
    durable across restarts.
-   The application is a single-process demonstration and does not
    include production rate limiting.
-   The audit log is not tamper-evident or backed by append-only
    external storage.
-   The offline answerer does not establish the quality or security of a
    real LLM.
-   The attack suite is finite, simulated, and cannot prove resistance
    to all prompt-injection or social-engineering attacks.
-   The current deployment should not be used with real confidential,
    employee, customer, or enterprise data.

A production deployment would require authenticated identity (for
example, OIDC/SSO), durable audit storage, operational monitoring, rate
limiting, least-privilege integration credentials, and renewed security
and quality evaluations against the selected production model.

For the detailed design, see
[`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) and
[`docs/HANDOVER.md`](docs/HANDOVER.md).

## Future improvements

-   Replace the simulated demo identity selector with authenticated
    sessions and role mapping.
-   Persist audit records and approval state in durable storage.
-   Add monitoring, structured operational telemetry, and rate limiting.
-   Evaluate real embedding models against the existing retrieval stress
    tests.
-   Add model-based faithfulness and answerability evaluation.
-   Expand the independent evaluation set and test the selected
    production LLM against the security suite.
-   Improve the web interface and responsive user experience.

## License

This project is licensed under the MIT License. See
[`LICENSE`](LICENSE).

------------------------------------------------------------------------

**Built as an end-to-end AI engineering portfolio project**,
demonstrating retrieval, application security, evaluation, testing, and
container-based deployment.
