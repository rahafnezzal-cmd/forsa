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
