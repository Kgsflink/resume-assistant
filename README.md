# Resume Assistant Pro — ATS Resume Optimizer 🎯

> Paste your resume → the engine analyzes it → **automatically keeps editing and re-scoring until the ATS score crosses your target (default 95%)** — with a strict no-fabrication guard.

[![CI](https://github.com/Kgsflink/resume-assistant/actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-27%20passing-brightgreen)](tests/)
[![Release](https://img.shields.io/badge/release-v2.0.0-blue)](../../releases/tag/v2.0.0)

> 📊 **[Project board — v2.1 / v2.2 roadmap](https://github.com/users/Kgsflink/projects/3)** — track features, priorities and progress there. · **[v2.0.0 release notes](https://github.com/Kgsflink/resume-assistant/releases/tag/v2.0.0)**

This is a full rebuild of the old "Resume + Job Assistant" Flask app into an **ATS-first optimizer**: instead of a rough match score, it now runs a real optimization loop (analyze → fix → re-score → repeat) against a transparent 100-point ATS rubric, plus an optional local LLM polish engine (**`akashps/Qwen3-4B-CyberSec`** from Hugging Face).

---

## ✨ What it does

1. **Takes your resume** — paste the text, upload `.txt` / `.md` / `.pdf`, or use the bundled sample.
2. **Scores it 0–100** on a 7-category ATS rubric (24 transparent checks — see below).
3. **Optimizes iteratively** — each iteration applies the highest-impact fix group, re-scores, and keeps going until the target score (default **95%**) is reached or every honest fix is exhausted.
4. **Guards the facts** — a safety net verifies that every email, phone, URL, date and number survives every rewrite. Nothing is invented; gaps that only a human can close honestly are listed as *manual suggestions*.
5. **Exports everything** — optimized resume (`.txt`), full Markdown report and a self-contained HTML score card.

### The optimize loop in one picture

```
            ┌──────────────────────────────────────────────┐
            │  paste/upload resume  +  target role + JD     │
            └──────────────────────┬───────────────────────┘
                                   ▼
            ┌──────────┐   ┌───────────────┐   ┌───────────────┐
   loop ───▶│  SCORE   │──▶│  PICK FIXES   │──▶│  RE-SCORE     │
            │  0–100   │   │ (rule engine / │  │  keep if ≥    │
            │          │   │  LLM polish)   │   │  improved      │
            └──────────┘   └───────────────┘   └───────┬───────┘
                   ▲                                     │
                   └──────────── repeat until ≥ target ─┘
                                   ▼
            optimized resume + change log + manual suggestions + reports
```

**Real run on the bundled weak sample** (`samples/weak_resume.txt`, role: Cloud Engineer):

```
Initial ATS score: 82.3%
  iter 1  applied keyword density + formatting      → 85.5%
  iter 2  applied pronoun cleanup                   → 88.1%
  iter 3  applied action-verb rewrites              → 88.5%
  iter 4  applied weak-phrase rewrites              → 93.9%
  iter 5  applied cliché cleanup                    → 95.3%  ✓ target reached
```

## 📸 Screenshots

| Web app — paste & run | Live loop | Final score card |
|---|---|---|
| ![input](screenshots/01_web_input.png) | ![live](screenshots/02_optimizing.png) | ![result](screenshots/03_results.png) |

| CLI run | HTML report |
|---|---|
| ![cli](screenshots/04_cli_optimize.png) | ![report](screenshots/05_html_report.png) |

## 🚀 Quick start

```bash
git clone https://github.com/Kgsflink/resume-assistant.git
cd resume-assistant

# one-shot setup
bash setup.sh                # creates .venv + installs deps
source .venv/bin/activate

# ── Web app ─────────────────────────────────────────────
python app.py                # → http://127.0.0.1:5000

# ── CLI ─────────────────────────────────────────────────
python cli.py optimize --input samples/weak_resume.txt \
       --role "Cloud Engineer" --target 95
python cli.py score   --input my_resume.txt --role "DevOps Engineer"
python cli.py roles                                   # list target roles

# ── Tests ───────────────────────────────────────────────
python -m pytest tests/ -v                             # 27 tests, offline
```

<details>
<summary>Setup without the helper script</summary>

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
</details>

### Optional: local LLM polish engine (Qwen3-4B-CyberSec)

The optimizer is fully functional with the deterministic rule engine alone. To also enable the local LLM polish pass with the fine-tune [`akashps/Qwen3-4B-CyberSec`](https://huggingface.co/akashps/Qwen3-4B-CyberSec):

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install transformers

# either let transformers cache it from the hub (default)…
export RESUME_LLM_MODEL=akashps/Qwen3-4B-CyberSec

# …or download once and point to the local folder:
huggingface-cli download akashps/Qwen3-4B-CyberSec --local-dir models/Qwen3-4B-CyberSec
export RESUME_LLM_MODEL=models/Qwen3-4B-CyberSec

python app.py        # the health badge shows the LLM status
```

- The LLM is used **after** the rule engine converges, to polish remaining weak bullets; its rewrites are accepted **only if the ATS score improves and every fact survives**.
- If transformers/torch are missing, the model fails to load, or RAM is too small (~10 GB for 4B on CPU), the app detects it once and silently falls back to the rule engine — nothing breaks.
- `LLM_ENABLED=0` forces rule-engine-only mode (this is what CI uses).

## 🧭 The ATS rubric (100 points, 7 categories)

| # | Category | Pts | Key checks |
|---|----------|----|------------|
| A | **Contact Information** | 10 | name, email, phone, location, LinkedIn |
| B | **Required Sections** | 12 | summary, skills, experience, education, projects, certifications |
| C | **Keyword Coverage** | 25 | role taxonomy (core 75% / secondary 25% weight) + optional JD terms, banded like commercial scanners |
| D | **Action Verb Openings** | 12 | experience/project bullets leading with strong verbs |
| E | **Quantified Impact** | 13 | measurable results per role/project + share of quantified bullets |
| F | **Formatting & Parseability** | 14 | wrapped-fragment joins (PDF paste damage), consistent markers, dates, headers, tabs/grid artifacts, length |
| G | **Writing Quality** | 14 | bullet length 12–38 words, no first-person pronouns, no "responsible for" filler, no clichés, parallel capitalized starts |

Every check is visible in the report with points, status and a fix hint — no black box.

## 🛠️ What the rule engine fixes (honestly)

| Fix group | Example rewrite |
|---|---|
| **formatting** | joins 19 hard-wrapped bullet fragments from PDF pastes, unifies `•`/`*` → `-`, canonicalizes headers |
| **action-verb rewrites** | `Application supports 500+ users…` → `Supports 500+ users…`; `Consistently ranked among…` → `Ranked consistently among…` |
| **weak-phrase rewrites** | `I was responsible for managing EC2 instances` → `Managed EC2 instances`; `assisted in` → `Supported` |
| **pronoun cleanup** | `I built…` → `Built…`; `my team` → `the team` |
| **cliché cleanup** | removes "team player / hard worker" sentences |
| **bullet sizing** | splits >38-word bullets at sentence boundaries; merges stubs |
| **keyword density** | adds a **Core Competencies** line using *only* keywords already present in your resume |

…and what it refuses to do: invent employers, dates, numbers, or skills. Those gaps are surfaced as **manual suggestions** (e.g. "kubernetes is missing — add it only if you actually have that experience").

## 🌐 HTTP API

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/upload` | POST | file → extracted text (`.txt`, `.md`, `.pdf`) |
| `/api/optimize` | POST | start a background optimize job → `job_id` |
| `/api/job/<id>` | GET | live status: iteration events + final result |
| `/api/analyze` | POST | one-shot score (no loop) |
| `/api/job/<id>/download/<fmt>` | GET | `resume` / `report-md` / `report-html` |
| `/healthz` | GET | app + LLM engine status |

```bash
curl -s localhost:5000/api/analyze -H 'Content-Type: application/json' \
  -d '{"resume_text":"…","role":"Cloud Engineer"}' | jq .score
```

## 📁 Project layout

```
app.py                       Flask web app (background jobs, live progress)
cli.py                       command-line interface (rich UI)
resume_assistant/
  parsing.py                 line-based resume parser (sections/entries/bullets)
  taxonomy.py                role keyword taxonomies (data/roles.json)
  scoring.py                 100-point ATS rubric, 24 checks
  fixes.py                   fact-preserving rewrite engine (7 fix groups)
  optimizer.py               the optimize-until-target loop + fact guard
  llm.py                     optional Qwen3-4B-CyberSec engine (transformers)
  report.py                  Markdown + self-contained HTML reports
templates/  static/          single-page web UI (vanilla JS, dark theme)
data/roles.json              9 role taxonomies — edit to add more
samples/                    demo resume, weak sample + real output/
tests/                      27 offline tests (rule engine only)
screenshots/                 real captured screenshots of the app
```

## ⚙️ Configuration

| Variable | Default | Purpose |
|---|---|---|
| `RESUME_LLM_MODEL` | `akashps/Qwen3-4B-CyberSec` | hub id or local folder for the LLM engine |
| `LLM_ENABLED` | `1` | `0` disables the LLM (rule engine only) |
| `PORT` / `HOST` | `5000` / `127.0.0.1` | web app binding |
| `DATABASE_PATH` | — | not needed anymore (rebuild removed SQLite) |

Role taxonomies live in `data/roles.json` — add your own role or extend keywords there; the scorer picks it up automatically.

## 🔒 Privacy & honesty

- Everything runs **locally** — no resume text ever leaves the machine (the LLM is local via transformers).
- The engine **never fabricates** facts; every rewrite passes a fact-survival guard (emails, phones, URLs, dates, numbers).
- The score is a transparent heuristic modeled on common ATS scanners — real ATS behavior varies by vendor.

## From the original project

The old app (resume/job match score + Qwen2.5-0.5B bullet rewrites + cover letters) became the seed for this rebuild. What changed: a real ATS rubric instead of a heuristic match score, an **iterative optimize-until-target loop**, the fact guard, PDF upload, a live web UI, 27 offline tests, CI, and the Qwen3-4B-CyberSec optional engine.

## License

MIT — see [LICENSE](LICENSE).
