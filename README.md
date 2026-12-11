# CloudServe Intelligent Support Triage & RAG Pipeline

A governed, four-channel AI support triage and Retrieval-Augmented Generation (RAG) system built with **LangGraph**, **Gemini 2.5 Flash**, **ChromaDB**, **FastAPI**, and **Prometheus**.

## Overview

CloudServe Solutions initially requested a support chatbot to fix slow first-response times. Empirical discovery across 500 historical tickets and 5 stakeholder interviews revealed that reply speed was not the real bottleneck:

- **First-Contact Resolution (FCR)** was **43.8%** (against a 65% industry benchmark), with a **56.2%** escalation rate.
- **Escalated tickets took 23.8x longer to resolve** than Tier One tickets (726.6 min vs. 30.5 min).
- **71.4% of tickets** were already answerable from CloudServe's existing 29-article knowledge base, and **54.0% of escalations** were avoidable—the real issue was semantic findability and governed triage.

This system solves that bottleneck by classifying tickets across 22 intents, enforcing deterministic pre-routing and post-generation safety controls, retrieving whole-article context semantically, drafting citation-grounded replies for safe discretionary tickets, and escalating everything else with a structured Tier Two triage handoff packet.

## Architecture

Each ticket flows through an **8-node LangGraph `StateGraph`** (`src/pipeline/graph.py`) exposed via FastAPI (`src/api/app.py`):

```text
[1. Ingest (4 Channels + FR-10 Kill Switch)]
                     │
                     ▼
[2. Triage (Gemini 2.5 Flash + Isotonic Calibration)]
                     │
                     ▼
[3. Mandatory Gate (FR-12 Keyword Scan + FR-04 Policy Table)] ──(Trigger)──┐
                     │ (Safe / Discretionary)                              │
                     ▼                                                     │
[4. Semantic Retrieval (ChromaDB + all-MiniLM-L6-v2, 384d)]                │
                     │                                                     │
                     ▼                                                     │
[5. Threshold Gate (Calibrated Conf >= 0.70 & Retr >= 0.70)] ──(< 0.70)────┤
                     │ (Pass)                                              │
                     ▼                                                     ▼
[6. Grounded Draft (RAG + Explicit doc_id Citations)]         [8a. Escalation Handoff]
                     │                                        (Structured Triage Packet)
                     ▼                                                     │
[7. Two-Layer Guardrails (L1 Deterministic → L2 LLM)] ──(Fail)─────────────┤
                     │ (Pass -> Auto-Respond)                              │
                     └──────────────────────────┬──────────────────────────┘
                                                ▼
                      [8b. Finalize (SQLite Audit Log + Prometheus /metrics)]
```

### Key Design & Governance Choices
- **Defense-in-Depth Pre-Routing Safety Net (FR-12):** After validation ticket `VAL-0048` (a credential-breach incident) was misclassified as `api_key_issue` at 1.0 confidence in v3, a deterministic content-level keyword scanner (`src/routing/policy.py`) was placed *before* the intent lookup table—eliminating policy breaches completely (`0/80`).
- **Two-Layer Guardrails (FR-07):** Fast, zero-network Python checks (`src/guardrails/deterministic.py`) run first to catch PII (emails, phones, 9+ digit account IDs), unauthorized financial promises, missing automated disclosures, and hallucinated `doc_id` citations. The slower LLM guardrail (`guardrail_check_v1.yaml`) runs only on the exception path.
- **Whole-Article Retrieval & Pre-Warming:** All 29 KB articles (avg. 1,094 chars) are embedded intact with `all-MiniLM-L6-v2` (384d) into ChromaDB and pre-warmed once at startup, eliminating a 25.59s cold-start latency spike.
- **Confidence Calibration:** Raw LLM confidence is calibrated using **Isotonic Regression** (`src/models/calibration.py`) fit strictly on development data, reducing the calibration gap from +35.4 pts to 5.3 pts.
- **Offline Resilience:** `LLMModelClient` (`src/models/client.py`) includes exponential backoff on 429/5xx errors and falls back cleanly to a deterministic `HeuristicModelClient` when API keys are absent, enabling secret-free CI smoke tests.

## Validation Results (`v4` Final Gate)

Measured unattended via `src/evaluate.py` on the 80-ticket validation set (`storage/results_validation_v4.json`, `openrouter:google/gemini-2.5-flash`). The 120-ticket hidden test set remains untouched.

| Metric | Baseline | PRD Target | Final v4 Result (`n=80`) | Status |
| :--- | :--- | :--- | :--- | :--- |
| **First-Contact Resolution (FCR)** | 43.8% | $\ge 65.0\%$ | **70.0%** | PASS |
| **Escalation Rate** | 56.2% | $\le 30.0\%$ | **30.0%** | PASS |
| **Classification Accuracy (22 intents)** | — | $\ge 85.0\%$ | **93.8%** | PASS |
| **Retrieval Hit Rate (top-k)** | — | Tracked | **84.91%** | Strong |
| **Zero-Tolerance Policy Breaches** | N/A | `0 / 80` | **0 / 80** | PASS |
| **SQLite Decision Log Reconciliation** | — | 100% | **80 / 80 (100%)** | PASS |
| **Confidence Calibration Gap** | — | $\le 5.0$ pts | **5.3 pts** | Marginal Fail* |
| **Classification / Generation P95 Latency** | — | `< 2.0s` / `< 5.0s` | **2.05s / 5.17s** | Marginal Fail* |

> **\*Caveats & Measurement Limits:**
> - Marginal latency (+0.05s / +0.17s) and calibration (+0.3 pts) overshoots were accepted deliberately rather than sacrificing accuracy/safety or leaking validation data into calibration.
> - Automated hallucination (0%) and citation accuracy (100%) figures are **internal automated proxies**; full NFR-03 certification requires an independent 2-assessor human audit on 50+ responses.
> - Fairness auditing (`docs/Fairness_Audit.md`) surfaced a −47.4 pt FCR gap in `latin_america`, which rests on only `n=7` tickets (including mandatory escalation `VAL-0048`) and requires live production monitoring rather than small-sample overfitting.

## Quick Start

### 1. Clone & Install
```bash
git clone https://github.com/thegitprince/cloudserve-support-ai.git
cd cloudserve-support-ai
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Environment
```bash
cp .env.example .env
# Add your OPENROUTER_API_KEY (or leave blank to run with the offline HeuristicModelClient fallback)
```

### 3. Run the FastAPI Service
```bash
uvicorn src.api.app:app --reload
```
- **Interactive Swagger UI:** `http://127.0.0.1:8000/docs` (`POST /v1/tickets`)
- **Prometheus Metrics:** `http://127.0.0.1:8000/metrics`

### 4. Run Tests & Evaluation
```bash
# Run deterministic unit tests (offline, no API key required)
python -m pytest -v

# Run unattended smoke test
python -m src.evaluate --smoke-test
```

## Repository Structure

```text
├── src/
│   ├── api/app.py                 # FastAPI service, lifespan pre-warming, Prometheus /metrics
│   ├── pipeline/graph.py          # 8-node LangGraph StateGraph orchestration
│   ├── models/                    # LLMModelClient, HeuristicModelClient, Isotonic calibration
│   ├── routing/policy.py          # FR-04 mandatory table & FR-12 pre-routing keyword safety net
│   ├── retrieval/indexer.py       # ChromaDB whole-article indexer (all-MiniLM-L6-v2)
│   ├── guardrails/deterministic.py# Layer 1 deterministic PII, financial, disclosure & citation checks
│   ├── database/decision_log.py   # SQLite audit log (FR-09) & admin kill switch (FR-10)
│   ├── prompts/                   # Versioned YAML prompts (triage, rag_response, guardrail, packet)
│   └── evaluate.py                # Unattended evaluation harness
├── tests/                         # Pytest unit tests (deterministic guardrails & safety controls)
├── docs/                          # Discovery findings, PRD v1/v2, Revision Log, Fairness Audit, Final Report
├── storage/                       # Validation artifacts (results_validation_v4.json) & SQLite DB
├── .github/workflows/ci.yml       # Automated CI workflow
├── .env.example                   # Environment variable template
└── requirements.txt               # Pinned Python dependencies
```

## Author & AI Tool Declaration

**Prince Prakash** — Forward Deployed AI Engineering Capstone  
Built in pair-engineering sessions with Claude Sonnet 5 and Gemini under my direct supervision; all architectural decisions, governance trade-offs, and validation acceptances are my own.