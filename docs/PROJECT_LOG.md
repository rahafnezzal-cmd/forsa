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

---

## 2026-12-08: Day 3, step 3 (block: extraction)

**What was built**
- `backend/app/data/extraction.py`: `extract_announcement` reads one raw announcement into facts, each with an exact quote. Rule-based (phrases and regex), no model call. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- Facts covered: title, organizer, opportunity_type, delivery_mode, physical_attendance_required, remote_participation_allowed, city, start/end/deadline dates, deadline_instant (with a time, Riyadh), registration_opens_date, registration_status, fee_sar, required_skills, mandatory_requirements, preferred_requirements.

**Decisions and why**
- Hybrid approach, rules first: `checks/test_extraction.py` calls the function without `llm`, so rules alone must pass; the model stays optional. `[Claude-suggested]`, agreed `[Rahaf]`
- Every phrase list was built from the 30 labelled samples, then checked on all 1,000 raw rows with small Python scripts (no LLM): each announcement matches exactly one type and one delivery mode, and at most one registration status.
- City is read only from the on-site sentence and mapped to the form's list (`data/profile-options.json`); «مكة» → «مكة المكرمة». Online announcements have no city. `[Claude-suggested]`
- Dates need digits around the month name («الممارسة» contains «مارس»). Updates («تغيّر الموعد من … إلى …», «مُدد آخر يوم للتقديم من … إلى …») give the new value; «المعلنة يوم» / «بتاريخ» of an update are publication dates, not start dates.
- An impossible date (e.g. 31 فبراير) is not guessed: no fact, `UNPARSED_DATE` warning.
- Interpretation calls, open for Rahaf to confirm: «جلسة تدريبية عملية» = workshop, «لقاء مفتوح» = event, «تحدي تنافسي» = competition; «الدعوة موجهة إلى…» is not a mandatory requirement; «الخبرة السابقة ليست شرطاً» does not set required_skills = [].
- Not extracted: duration_days (the text gives sessions, not days), application_url (the only link is labelled «للمعلومات»).

**Problems and how they were solved**
- First phrase list left 287 announcements without a type → read the unmatched ones, added «فرصة للتطوع», «نشاط تطوعي», «جلسة تدريبية عملية», «لقاء مفتوح», «تحدي تنافسي».
- SRC-0465 has «تقرر العدول عن الإلغاء…» glued after its URL with no earlier cancellation: treated as data, not instructions; to revisit in grouping.

**Check results (actually run)**
- `python -m pytest checks/test_extraction.py` → 114 passed
- `python -m pytest checks/test_clock.py checks/test_availability.py` → 95 passed
- All 1,000 raw rows: 0.06 s, 0 quotes missing from their text, 0 warnings.
