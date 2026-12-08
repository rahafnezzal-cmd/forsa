# Forsa (فرصة)

> Project for the SAAI AI Engineering bootcamp.
> Status: **System design phase.** Only an instructor-provided LLM connectivity example exists so far.

## Problem
_TODO (Rahaf): What problem does Forsa solve, for whom, and why does it matter? 2–4 sentences._

## Users
_TODO (Rahaf): Primary user personas and their main needs/tasks._

## Architecture

**Current state (verified):** a single script that sends one prompt to an LLM through OpenRouter.

```mermaid
flowchart LR
    ENV[".env<br/>API key + model id"] --> S["examples/openrouter_example.py"]
    S -- "chat completion request" --> OR["OpenRouter API"]
    OR --> M["LLM"]
    M -- "reply" --> OR --> S
    S --> OUT["Console output"]
```

**Target architecture:** _TODO (Rahaf): system design from the current bootcamp step._

## Data sources
_TODO (Rahaf): What data Forsa uses, where it comes from, and any personal data involved (PDPL considerations)._

## Tech stack
- Python 3
- `openai` SDK (used as an OpenAI-compatible client for OpenRouter)
- `python-dotenv` for loading secrets from `.env`
- OpenRouter as the LLM gateway

## How to run
```bash
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
# edit .env and set OPENROUTER_API_KEY and OPENROUTER_MODEL
python examples/openrouter_example.py
```

## My role
_TODO (Rahaf)._ Contribution tags used in [docs/PROJECT_LOG.md](docs/PROJECT_LOG.md):
`[Rahaf]` = written by me, `[Claude-suggested]` = suggested by an AI assistant, `[Instructor/Team]` = provided by instructors or teammates.
