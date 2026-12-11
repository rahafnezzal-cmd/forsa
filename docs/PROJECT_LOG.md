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

---

## 2026-12-08: Day 3, step 4 (block: grouping)

**What was built**
- `backend/app/data/grouping.py`: `group_announcements` groups announcements into opportunities and settles one value per field. `[Rahaf]`
- `backend/app/text.py`: `normalize_arabic` (أ/إ/آ→ا, ة→ه, ى→ي, no tashkeel or tatweel), shared with search later. `[Rahaf]`

**Decisions and why**
- Same opportunity = same normalized organizer + same normalized title. Same title alone is not enough (two organizers can share a title); same organizer alone is not enough. Confirmed `[Rahaf]`.
- An announcement with no organizer or no title stays on its own: without both, a repost cannot be proven. Confirmed `[Rahaf]`.
- Disagreeing values: the later post is an update and wins, unless a post says «تظهر هنا معلومة مختلفة عن الرسوم / عن موعد التقديم» → the field becomes a conflict (no value, both values in `conflict_values`). Never pick a side.
- Opportunity ID comes from the earliest source ID (`OPP-xxxx`), so it is stable across runs.

**Check results (actually run)**
- `python -m pytest checks/test_grouping.py checks/test_extraction.py checks/test_clock.py checks/test_availability.py` → 287 passed
- All 1,000 raw rows: 900 opportunities (800 single, 100 with two posts), 10 with a conflict (5 `fee_sar`, 5 `deadline_date`), every source ID covered, same IDs on a second run.

**Evidence**
- Files: `backend/app/data/grouping.py`, `backend/app/text.py`
- Commit: `8d34389` Implement group_announcements

---

## 2026-12-08: Day 3, step 5 (blocks: prepare + repository)

**What was built**
- `backend/app/data/store.py` (new): saves opportunities to JSON and reads them back with the same types (dates as `{"$date": …}`, datetimes as `{"$datetime": …}`, sets as sorted lists). One file for both directions so they cannot drift apart. `[Claude-suggested]`
- `backend/app/data/prepare.py`: `prepare` reads the raw CSV as written, extracts, sets aside rows with no title or type (with the reason), groups, and writes `data/prepared/store.json`. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- `backend/app/repository.py`: `OpportunityRepository` loads the store once; `is_ready()` is False (never raises) when the store is missing or broken; `get_details` fills the details page from the settled facts. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- `data/prepared/store.json` generated (must be committed for Day 5).

**Decisions and why**
- One JSON file, sorted keys, written to a temporary file then renamed: same input gives a byte-identical file, and a crash never leaves half a store.
- `evidence_version` = SHA-256 of the raw CSV, so a details page shows which data it came from.
- `deadline` shows `deadline_instant` when there is one, else `deadline_date`. `cost` stays None when the fee is unknown (unknown fee ≠ free).
- Conflicts become Arabic sentences in `data_warnings` (e.g. different fees → «تأكد من الرسوم لدى الجهة المنظمة»), never a field name.
- Set-aside rule (no title / no type) hits no row today; it exists so a bad row stays visible instead of silently disappearing.

**Check results (actually run)**
- `python -m pytest checks/test_prepare.py checks/test_repository.py` → 18 passed
- All checks for finished blocks (prepare, repository, grouping, extraction, clock, availability) → 306 passed
- `python -m app.data.prepare` twice → 1000 announcements → 900 opportunities, 0 set aside; same SHA-256 both runs.
- Running server: `GET /ready` → storage true, application false (workflow not written yet, expected); `GET /api/v1/opportunities/OPP-0081` → 200 with details.

**Evidence**
- Commit: `31110f3` Implement prepare and OpportunityRepository with a JSON store

---

## 2026-12-08: Day 3, step 6 (block: constraints)

**What was built**
- `backend/app/rules/constraints.py`: `check_constraints` gives `fits` / `fails` / `unknown` with reasons, unknown fields and missing profile fields. One small function per rule (city, type, delivery mode, dates, budget, duration, skills); the verdict is decided once at the end. Code written by Claude at Rahaf's request. `[Claude-suggested]`

**Decisions and why**
- A field in `opp.conflicts` is read as unknown, never as one side.
- City and skills are compared after `normalize_arabic` (spelling and letter case do not matter).
- Hybrid with remote allowed but attendance not stated → `unknown`, not `fails` (unknown is a value). Checked on the data: all 264 hybrid opportunities state that the first meeting must be attended in person, so this case does not occur today; it is a safeguard. Confirmed `[Rahaf]`.
- «الخبرة السابقة ليست شرطاً» is NOT read as `required_skills = []`: the labelled samples mark skills as absent for it (SRC-0700, SRC-0691), and SRC-0666 has the same phrase next to «معرفة Excel مطلوبة». Kept as is `[Rahaf]`.
- Consequence to handle later: only 38 of 900 opportunities state their skills, so most verdicts are `unknown`. Unknown is not excluded: steps 8–9 should rank `fits` before `unknown`, say what is unknown, and ask the user (`needs_info`) when the gap is in the profile.

**Check results (actually run)**
- `python -m pytest checks/test_constraints.py` → 44 passed
- `python -m pytest checks` → 351 passed, 106 failed; every failure is in a block not written yet (llm_client, request_reading, retrieval, tools, validation, workflow).

---

## 2026-12-08: Day 3, step 7 (blocks: LLM client + request reading)

**What was built**
- `backend/app/llm/client.py`: `ModelClient.complete` posts to OpenRouter `/chat/completions`, asks for the JSON schema (`response_format`), then validates the answer itself with `jsonschema`. One time limit for the whole call, retries included. 401 → key rejected (no retry), 429 → rate limited, 5xx / network → at most 2 retries (0.5 s, 1 s), then `ModelExecutionError`. Bad answers → `InvalidModelOutputError`, with the raw answer (first 500 chars) logged, never the key. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- `backend/app/understanding/request_reading.py`: `read_request` makes one model call with a strict schema (every key required, null = not stated, cities limited to `profile-options.json`), re-checks the answer, then merges it with the form. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- `backend/requirements.txt`: added `jsonschema==4.25.1` (needed on Render too).

**Decisions and why**
- The profile city is never borrowed as a filter: where the user lives is not what they asked for.
- Query vs form: a form value the query does not mention is kept; lists that overlap give their overlap (the query narrows the form); no overlap or a different number/date → field in `conflicts`, form value kept until the user chooses.
- The system prompt says the request is data, not instructions (prompt-injection safety), and gives today's date from `CLASSROOM_NOW` so «نوفمبر» resolves to 2026.
- `readable` is plain Arabic (e.g. «الرسوم حتى 100 ريال»).

**Check results (actually run)**
- `python -m pytest checks/test_llm_client.py checks/test_request_reading.py checks/test_clock.py` → 95 passed
- Live call with the real key (`openai/gpt-oss-120b`), 2 requests:
  - «أبحث عن ورشة عن بُعد في تحليل البيانات، برسوم لا تتجاوز ١٠٠ ريال» → topic تحليل البيانات, workshop, online, ≤ 100 SAR (2.9 s)
  - «دورة بايثون حضورية في جدة خلال نوفمبر، ولا أبي مسابقات» → topic بايثون, course, excluded competition, جدة, in_person, 2026-11-01..2026-11-30 (3.7 s)
- `python -m pytest checks` → 384 passed, 73 failed; every failure is in a block not written yet (retrieval, tools, validation, workflow).

---

## 2026-12-08: Day 3, step 8a (block: retrieval)

**What was built**
- `backend/app/search/retrieval.py`: `search` ranks candidates with BM25 over the title (weight ×3) and the latest announcement text. Words are normalized (`normalize_arabic`), the article «ال» (with و/ب/ف/ك/لل) is removed, and stopwords (including type words such as «دورة»، «نشاط», which are filters, not topics) are dropped. A candidate must share at least half of the topic words, so an unrelated topic returns nothing. Code written by Claude at Rahaf's request. `[Claude-suggested]`

**Decisions and why**
- Method: Rahaf first chose embeddings through the API `[Rahaf]`. A live test showed OpenRouter returns 404 for both `openai/text-embedding-3-small` and `qwen/qwen3-embedding-8b` ("guardrail restrictions and data policy" on the account), and `checks/test_retrieval.py` runs offline. Decision: BM25 now; Rahaf asks the instructor about the account privacy setting; embeddings may be added later as a reranker on top of BM25 and measured on Day 4 `[Rahaf]`.
- Found on real data: «بايثون» returned 0 results because the data writes «Python». Added a small alias table for the only four Latin-script tools in the raw file (Power BI 79 rows, Python 72, SQL 70, Excel 66). This is the synonym weakness of keywords; embeddings would solve it more generally.

**Check results (actually run)**
- `python -m pytest checks/test_retrieval.py` → 22 passed
- Real store: «بايثون» → «مقدمة في Python»; «باور بي آي» → «لوحات Power BI»; DEV-03 query → «استعلامات SQL للبيانات»; «رحلات فضائية إلى المريخ» → no result.

---

## 2026-12-08: Day 3, step 8b (blocks: tools + validation)

**What was built**
- `backend/app/tools.py`: `search_opportunities` runs availability → constraints → `search` and returns JSON-ready dicts with the documented keys (plus `missing_profile_fields`). Not registrable or `fails` → left out; `unknown` kept and labelled. `find_candidates` does the same work but returns `Candidate` objects for the workflow. `get_opportunity_details` gives each settled fact with its quote and the `source_id` it was quoted from, refuses IDs outside this search's candidates, and leaves unknown facts out. `check_deadline` wraps availability. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- `backend/app/validation.py`: `validate_recommendations` rejects invented IDs, foreign or invented source IDs, title/location/mode/deadline that differ from the settled facts (None where the data is silent), duplicates, more than 3, closed/passed candidates, and unknown availability not shown as `uncertain` with a caveat. Code written by Claude at Rahaf's request. `[Claude-suggested]`

**Decisions and why**
- Validation adds one rule, stricter than the spec, never looser: a candidate that fails a constraint is never shown, and one with `unknown` constraints (e.g. fee not stated) must be `uncertain` with a caveat; "confirmed" would claim what the data does not say.
- Ranking in tools: topic score first; on a tie, `fits` before `unknown`, then `open` before `unknown` availability.
- No topic words (e.g. «ورشة في جدة») → no ranking; the filters alone decide.

**Open point for step 9**
- DEV-01 by hand (topic «إدارة مشروع صغير», city مكة المكرمة): tools return OPP-0370 (SRC-0370, availability unknown, score 47.4) first, then OPP-0081 (SRC-0081, open, 43.4). The eval accepts SRC-0081 and lists SRC-0370 as uncertain. The workflow must decide how certainty and topic score combine when it picks the top 3.

**Check results (actually run)**
- `python -m pytest checks/test_tools.py checks/test_validation.py` → 16 + 26 passed
- `python -m pytest checks` → 448 passed, 9 failed; all 9 in `test_workflow_contract.py` (step 9 not written yet).

---

## 2026-12-08: Day 3, step 9 (design layer: workflow)

**What was built**
- `backend/app/workflow.py`: `discover` runs `read_request`, returns `needs_info` on a query/form conflict, then a centralized multi-agent loop, builds recommendations from the data, validates them, and answers `ok` or `no_match`. The whole run is in a worker thread under `workflow_timeout_seconds`. `application_is_ready` = key + model set + store ready. Code written by Claude at Rahaf's request. `[Claude-suggested]`
- `backend/app/agents/` (new): `common.py` (one schema-checked model call per agent turn, safety text, time budget), `coordinator.py`, `searcher.py`, `verifier.py`. `[Claude-suggested]`
- `backend/DESIGN.md`: shape, steps, tools per agent, stop rules, traces, known limits. `[Claude-suggested]` from Rahaf's decisions.

**Decisions and why**
- Design: several agents, centralized (coordinator + searcher + verifier). Chosen by Rahaf `[Rahaf]` after the trade-offs (speed, cost, repeatability, debugging) were laid out.
- Ranking: the closest topic match first, even when its registration status is unknown (shown as `uncertain` with a caveat). Chosen by Rahaf `[Rahaf]`.
- Agents only choose and explain: the IDs they may name are an `enum` of this request's tool results; title, city, mode, deadline and sources are copied from the data by code; caveats are written by code from the rules' unknowns.
- The coordinator is offered only the steps valid in the current state; at most 2 searches and 1 verification. An agent failure falls back to the code's ranking; `read_request` failure and validation failure stay errors (validation is never loosened).
- The searcher may keep none of the results; that is respected (→ `no_match` or another search).

**Check results (actually run)**
- `python -m pytest checks` → 461 passed (all blocks, including `test_workflow_contract.py`).
- `python -m evals.run_eval --only DEV-01` (live model) → PASS: `ok` with SRC-0370 (uncertain) and SRC-0081, about 32 s.
- Running server: `GET /ready` → `ready` (storage true, application true).
- Full 24-case eval not run yet (step 10).

---

## 2026-12-10: Step 10 (eval + fixes) and Day 5 (deploy on Render)

**What was built**
- Step 10 rule fixes (commit `3ca57fd`), code written by Claude at Rahaf's request `[Claude-suggested]`:
  - `agents/searcher.py`: re-search words may not widen the topic; a candidate whose fact is unknown on a filter the user asked for is left out (a conflicting fact stays and is shown `uncertain`). Basis: the eval labels `fee_unknown` as excluded.
  - `agents/verifier.py`: the verifier only writes reasons for the top 3; it no longer drops results.
  - `workflow.py`: Arabic count forms in the `ok` message.
- `backend/DESIGN.md` updated for these rules `[Claude-suggested]`.
- Deployed on Render `[Rahaf]` (with step-by-step prompts from Claude, and Claude in the browser doing the dashboard steps):
  - Backend (Docker web service "forsa"): https://forsa-ith9.onrender.com
  - Frontend (static site "fursah-web"): https://fursah-web-wfui.onrender.com
  - Live URLs added at the top of `README.md` and `README.ar.md`.

**Decisions and why**
- The repo root is `fursah-starter/` itself, so Render's Root Directory is left empty (DEPLOY.md assumes a parent folder).
- The three extra search fixes (title boilerplate stopwords, majority topic coverage, never drop a full-title match) are postponed: deploy a stable version first.

**Problems and fixes**
- My mistake while fixing: I inserted `answers_the_request` inside the `Searcher` class; 7 checks failed and one eval run was invalid (50 ERROR runs). Moved the function to module level; since then the eval only runs after all checks pass.
- `/ready` 503 on Render (`application: false`): no environment variables were saved on the service. Added `OPENROUTER_API_KEY` and `FURSAH_MODEL`, redeployed → 200.
- Search on Render failed with `FURSAH_MODEL_ERROR` (OpenRouter HTTP 402, insufficient credits): the key on Render belonged to an account with no credits. The key was replaced on Render by Rahaf → search works.
- Not a bug: a result showing deadline 2026-10-26 is still open, because "today" is fixed to 2026-10-18 (`clock.py`).

**Eval results (actually run, live model)**

| Run | Result |
|---|---|
| Before fixes, 1 run | 20/24 PASS (failed: DEV-04, DEV-06, DEV-20, DEV-22) |
| After fixes, `--repeats 3` | 66/72 runs PASS; pass^3 20/24. DEV-06/20/22 now 3/3. Still unstable: DEV-04 2/3, DEV-09 2/3, DEV-08 1/3, DEV-11 1/3 |

**Check results (actually run)**
- `python -m pytest checks` → 461 passed.
- `npm run build` in `frontend/` → built.
- Render: `GET /health` → 200 `{"status":"ok","service":"fursah-api"}`; `GET /ready` → 200 `ready` (checked by Claude with curl). Frontend URL → 200.
- Live search on the deployed site («أبحث عن نشاط في استعلامات SQL للبيانات في الأحساء») → 3 results, as reported by Claude in the browser; not run by Claude Code.

**Open points**
- Day 4 note: DEV-16 labels SRC-0320/0321 as `date_conflict`, but grouping treats the later post as an update.
- Ask the instructor about the OpenRouter privacy setting (embeddings returned 404).

---

## 2026-12-10: Day 4 (2.2 tracing, 2.3 graders, 2.4 diagnose and fix) and README polish

**What was built** (code written by Claude at Rahaf's request, `[Claude-suggested]`)
- Relevance shown in the UI («الملاءمة») is now topic coverage (title word 1, text word 0.7), capped at 85% for uncertain results; before, the first result always showed 100% (commit `b77e9f5`).
- 2.2: custom spans (model called with httpx → `FURSAH_PHOENIX_INSTRUMENT=none`): `llm.complete` (prompt, answer, tokens, retries), `reader.read_request`, `tool.search_opportunities`, `agent.searcher`, `agent.coordinator`, `agent.verifier`, `validation.recommendations`. Table in `backend/DESIGN.md`. Phoenix itself was not installed or opened yet; spans were read in memory by `run_eval`.
- 2.3: 8 graders added in `backend/evals/graders.py`: `reader.constraints`, `rules.no_excluded`, `search.recall`, `agent.searcher_keeps`, `workflow.no_lost_results`, `answer.uncertain_flagged`, `answer.grounded`, `cost.llm_calls`. No LLM judge yet.
- Team cases `backend/evals/team_cases.jsonl` (labelled before running): TEAM-01 city conflict → `needs_info`, TEAM-02 budget conflict → `needs_info`, TEAM-03 chess (no announcement mentions it; checked with grep) → `no_match`.
- Team-defined check (controlled failure): DEV-01 with a deliberately wrong key → `status: error`, a user-level message, no key and no traceback in the output.
- README.md / README.ar.md: "How my build works" section (flow diagram, design principles, eval numbers).

**Diagnose and fix (2.4): rules, not cases**
| Failure seen in the graders/trace | Rule fixed |
|---|---|
| DEV-01 → `no_match` although the searcher kept SRC-0081: a second search kept nothing and replaced the first shortlist | Another search may add to the shortlist, never remove from it |
| DEV-09: «تصميم رسائل صحية» for «تصميم هوية مبسطة» (one title word + one text word) | The title must name at least half of the topic words (checked first: no labelled acceptable/uncertain source of the 24 cases is lost) |
| DEV-05: a re-search with other words returned «رسائل صحية» for «الكتابة العربية» | Results of other words must still cover the user's own topic |
| DEV-12, DEV-19 → `error`: the reader's answer was malformed JSON | read_request asks once more on a malformed answer (one call when the answer is valid) |
| DEV-16 → `needs_info`: «قبل منتصف نوفمبر» read as 11-14 vs the form's 11-15 (seen in 1 of 4 live reads) | Query and form dates ≤ 3 days apart are the same request; the form's date is kept |

**Eval results (actually run, live model, `--repeats 3`)**
| Run | Shared cases (24 × 3) | pass^3 | Team cases (3 × 3) |
|---|---|---|---|
| Step 10 baseline (old graders) | 66/72 | 20/24 | — |
| Day 4 baseline (new graders + DEV-01 fix) | 67/72 | 19/24 | 3/3 (1 run) |
| After the 4 rule fixes | **71/72** | **23/24** | **9/9** |
Remaining failure: DEV-04 run 1, `search.recall`: found «قراءة التقارير المالية» for «القراءة مع الأطفال»; probably the model read the topic as «القراءة» only (not confirmed: no saved trace).

**Check results (actually run)**
- `python -m pytest checks` → 461 passed after every change.

**Open points**
- Run Phoenix (`pip install -r requirements-observability.txt`, `phoenix serve`) and show a trace to the instructor (2.2 hand-in).
- 2.1 audit template not filled yet. An LLM judge for the wording of `reason` is not written.

---

## 2026-12-10: Live-site testing by Rahaf → two reader fixes

**Found by Rahaf on the deployed site** `[Rahaf]`
- «الجوف سكاكا» → «الموضوع: null، المدينة: الجبيل»: a placeholder topic shown to the user and a city the query never names.
- «برسوم لا تتجاوز 100 ريال» → «الموضوع: null» → `no_match`: the word "null" became the search topic.
- «ورشه عمل ذكاء اصطناعي في الرياض» → `no_match`: correct; no announcement in the 1,000 mentions AI (checked with grep). The data has 31 topics.

**Fixes** (`app/understanding/request_reading.py`, written by Claude, `[Claude-suggested]`)
- A placeholder topic ("null", "none", "لا يوجد" …) means no topic; the filters alone decide.
- A city the query does not name → the model is asked once more. The checks require trusting the model's city after that (a fake model in `test_request_reading.py` returns a city absent from its query), so it is not dropped.
- When the model returns no city but the query names a catalog city word for word, code adds it («الخبر» excluded: it is also an everyday word).
- Prompt: only cities the request names; a region (الجوف، القصيم) is not a city.

**Check results (actually run)**
- `python -m pytest checks` → 461 passed.
- Live reads: «الجوف سكاكا» → المدينة: سكاكا (2 of 2); «برسوم لا تتجاوز 100 ريال» → الرسوم حتى 100 ريال, no topic; «ورشه عمل ذكاء اصطناعي في الرياض» → topic, workshop, الرياض. Full eval not rerun after these fixes.
- Follow-up (live site after `1722f61`): both requests were read correctly but ended in `no_match`. The search tool returned 10 opportunities; the searcher agent kept none ("User did not specify a topic"). Rule fixed in `workflow.py` `[Claude-suggested]`: with no topic words the searcher agent is not asked; the rules in code decide (as DESIGN.md already said). Local end-to-end (TestClient, live model): «برسوم لا تتجاوز 100 ريال» → ok, 3 results (fees 0/75); «الجوف سكاكا» → ok, 2 in سكاكا + 1 online. `pytest checks` → 461 passed.
