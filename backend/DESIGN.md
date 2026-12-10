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

`deps.tracer` writes one line per step, with the `request_id`, elapsed time and the `source_id`s involved: `read_request` (success / conflict), `search_N` (found, kept), `decide_N` (the coordinator's choice), `verify` (picked / fallback), `validate` (success / rejected). Phoenix spans come on Day 4.

## Known limits

- Search is keywords (BM25) with a small alias table (بايثون → Python, …). Embeddings were the first choice but OpenRouter refused them under the account's data policy; to revisit with the instructor.
- Most announcements do not state required skills, so most results are `uncertain`.
- DEV-01 with the live model: `ok` in about 32 s (5–6 model calls). Several agents cost time compared with a fixed pipeline; the eval on Day 4 will show whether they also improve answers.
