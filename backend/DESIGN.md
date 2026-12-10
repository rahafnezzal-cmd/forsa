# Design

**English** | [العربية](DESIGN.ar.md)

## Shape

**Several agents, centralized** (Rahaf's choice). One **coordinator** agent decides what happens next; it hands work to a **searcher** agent and a **verifier** agent, which never call each other. Code keeps the hard rules, builds every fact the user sees, and validates the reply.

Why centralized: one place decides, so the loop is easy to bound and to trace. The searcher and the verifier each have one job and see only the tool results they need.

## Steps

| # | Who | Input | Output |
|---|---|---|---|
| 1 | `read_request` (model, 1 call) | Arabic query, form, profile | `SearchFilters` (schema-checked; cities only from `profile-options.json`) |
| 2 | code | filters | query/form conflict → **`needs_info`** (asks which side wins), stop |
| 3 | searcher agent | filters (+ other topic words from the coordinator on a 2nd search; they may not widen the topic) | runs the search tool, keeps ≤ 5 on-topic IDs; code first drops any candidate whose fact is unknown on a filter the user asked for |
| 4 | coordinator agent | request, last results, what the searcher kept | `verify`, `search` (with other words for the same topic), or `finish` |
| 5 | verifier agent | details + deadline tool results for the top 3 of the shortlist | a short Arabic reason per ID; it explains only and never drops a result (code falls back to a default reason) |
| 6 | code | picks | `Recommendation`s: title, city, mode, deadline, sources copied from the data; caveats written from the rules' `unknown`s |
| 7 | `validate_recommendations` | recommendations, this request's candidates | **`ok`**, or an error reply if anything is unsupported |
| — | code | nothing kept / coordinator says `finish` | **`no_match`** with the filters in words |

Ranking (Rahaf's choice): the closest topic match comes first, even when its registration status is unknown; such a result is shown as `uncertain` with a caveat.

Unknown vs filters (step 10): an unknown fact (e.g. fee not stated) never matches a filter the user asked for, so that candidate is left out; a fact with conflicting sources stays and is shown as `uncertain`.

Relevance shown to the user (`relevance_score`, «الملاءمة»): the share of the topic words found in the opportunity (title word = 1, text-only word = 0.7), so it does not depend on the other results. An `uncertain` result is capped at 85%, so it never looks like a perfect fit. No topic words → no number. It replaced a score relative to the top result, which always showed the first result as 100% (misleading).

## Tools

| Agent | Tools | Why |
|---|---|---|
| searcher | `find_candidates` / `search_opportunities` | availability + constraints + BM25 in code, so no agent can bring back an opportunity the rules excluded or loosen a hard filter; the agent may only change the topic words and choose what to keep |
| verifier | `get_opportunity_details`, `check_deadline` | facts with their quotes and `source_id`, and whether registration is open, so the reason is grounded |
| coordinator | none | it only chooses the next step |

Guardrails: every agent answers a JSON schema built for that call; the IDs it may name are an `enum` of the IDs the tools returned in this request. Announcement text is passed as data, with an instruction to ignore any command inside it.

## Where it stops

- At most **2 searches** and **1 verification**; the coordinator is offered only the steps that make sense in the current state (`enum`), so it cannot loop.
- One time limit for the whole request (`workflow_timeout_seconds`, 90 s) → `WorkflowTimeoutError`. An agent is skipped when a model call would not fit in the time left.
- An agent that fails or answers outside its schema → the code takes that step itself (tool ranking, template reason). `read_request` failing is an error reply: without it the request was not understood.
- Validation failing is never loosened: the reply is an error with a reference code.

## What I trace

`deps.tracer` writes one line per step, with the `request_id`, elapsed time and the `source_id`s involved: `read_request` (success / conflict), `search_N` (found, kept), `decide_N` (the coordinator's choice), `verify` (picked / fallback), `validate` (success / rejected).

Phoenix spans (Day 4; the model is called with `httpx`, so `FURSAH_PHOENIX_INSTRUMENT=none` and every span is our own). All nest under `POST /api/v1/discover`:

| Span | Kind | Key attributes | Grader that reads it |
|---|---|---|---|
| `llm.complete` | LLM | prompt, answer, model, `llm.token_count.*`, retries | `cost.llm_calls` |
| `reader.read_request` | CHAIN | query in, `reader.topic`, `reader.cities`, `reader.max_budget_sar`, dates, conflicts | `reader.constraints` |
| `tool.search_opportunities` | TOOL | `tool.name`, arguments, `search.source_ids` after the rules | `rules.no_excluded`, `search.recall` |
| `agent.searcher` | AGENT | `searcher.kept_source_ids` | `agent.searcher_keeps`, `workflow.no_lost_results` |
| `agent.coordinator` | AGENT | allowed steps, chosen step, other words, fallback | — (read in traces) |
| `agent.verifier` | AGENT | IDs, how many reasons came back | — |
| `validation.recommendations` | GUARDRAIL | sources, `validation.passed` | `answer.grounded` |

Profile data is not put on spans; the prompt on `llm.complete` holds the user's query (Phoenix runs locally only).

## Known limits

- Day 4 eval (24 shared cases × 3 runs, live model): 71/72 runs pass, pass^3 23/24. The one failure (DEV-04, 1 run of 3): the search found «قراءة التقارير المالية» for «القراءة مع الأطفال», probably because the model read the topic as «القراءة» only; the trace was not saved, so this is not confirmed. Logged as model variance, not fixed case by case.
- The model sometimes returns malformed JSON (an echo of the input, or a cut-off answer). The reader asks once more; the agents fall back to the code's ranking or template reasons.
- Search requires the title to name at least half of the topic words. This fits this data (titles are topic names) but may miss an announcement whose title uses other words for the same topic.

- Search is keywords (BM25) with a small alias table (بايثون → Python, …). Embeddings were the first choice but OpenRouter refused them under the account's data policy; to revisit with the instructor.
- Most announcements do not state required skills, so most results are `uncertain`.
- DEV-01 with the live model: `ok` in about 32 s (5–6 model calls). Several agents cost time compared with a fixed pipeline; the eval on Day 4 will show whether they also improve answers.
