# Forsa: Project Log

Tags: `[Rahaf]` written by Rahaf · `[Claude-suggested]` suggested by an AI assistant · `[Instructor/Team]` provided by instructors/team.

---

## 2026-12-08: Repo setup (bootcamp step: system design / architecture)

**What was built**
- Project folder `forsa/` created with `docs/` and `examples/`. `[Claude-suggested]`
- `examples/openrouter_example.py` copied in unchanged: sends "Hello!" to an LLM via OpenRouter. `[Instructor/Team]`
- `.env.example` with variable names only (`OPENROUTER_API_KEY`, `OPENROUTER_MODEL`). `[Instructor/Team]`
- `.gitignore` extended (secrets, Python cache, venv, editor files). `[Claude-suggested]`
- `requirements.txt` (`openai`, `python-dotenv`). `[Claude-suggested]`
- `README.md` skeleton; Problem/Users/Data/Target architecture left as TODO for Rahaf. `[Claude-suggested]`

**Decisions and why**
- New folder under `Projects/` instead of `Downloads/`: a durable, dedicated location for the project repo.
- Instructor script kept unchanged so its origin stays clear.
- README design sections left empty on purpose: they are Rahaf's system design work for this step.

**Problems and how they were solved**
- Git is not installed on the machine → solved: Rahaf installed Git 2.56.1, set her Git identity, repo initialised on `main`. `[Rahaf]`

**Verified**
- `python examples/openrouter_example.py` run from the project root: the model replied "Hello! 👋 How can I assist you today?", so the API key and model in `.env` work.
- `.env` is ignored by Git (checked with `git status --ignored`).

**Evidence**
- Files: `README.md`, `docs/PROJECT_LOG.md`, `.gitignore`, `requirements.txt`, `examples/openrouter_example.py`
- Commits: `438cfa4` Initial project setup.

---

## 2026-12-08: Day 3, step 1 (run the kit)

**What was built**
- Instructor starter kit `fursah-starter-student.zip` extracted unchanged into the repo. `[Instructor/Team]`
- `CLAUDE.md` project brief added at the repo root. `[Rahaf]`
- Earlier placeholder files (`examples/openrouter_example.py`, root `requirements.txt`, `.env.example`, old README) removed; this log kept. `[Claude-suggested]`, decision `[Rahaf]`
- `backend/.venv` created with Python 3.12.10 and `requirements-dev.txt` installed. `[Claude-suggested]`
- `backend/.env` created from `.env.example` with the OpenRouter key and `FURSAH_MODEL=openai/gpt-oss-120b` (not committed). `[Claude-suggested]`

**Decisions and why**
- Repo option (a): the GitHub repo `forsa` now holds the starter kit, with history kept, instead of a second repo. `[Rahaf]`
- Python 3.12 instead of the machine default 3.15: `pydantic-core` has no prebuilt wheel for 3.15 and building it needs MSVC; the backend README asks for 3.12 on Windows.

**Problems and how they were solved**
- `pip install` failed on Python 3.15 (`link.exe not found` while building `pydantic-core`) → installed Python 3.12 with `py install 3.12` and recreated `.venv`.

**Check results (actually run)**
- `GET /health` → 200 `{"status":"ok","service":"fursah-api"}`
- `GET /ready` → 503 (storage and application not ready: expected before the blocks are written)
- `python -m pytest checks/test_availability.py checks/test_clock.py` → 95 passed

**Evidence**
- Commit `b4b8f42` Replace placeholder project with FURSAH starter kit
