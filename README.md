# langgraph-pr-reviewer

![CI](https://github.com/Shivakrishna8686/langgraph-pr-reviewer/actions/workflows/ci.yml/badge.svg)

A stateful, crash-safe **GitHub PR Reviewer** built with **LangGraph** and durable SQLite checkpointing (`SqliteSaver`). Pauses mid-workflow using `interrupt()`, exits Python cleanly, and resumes from the exact saved `thread_id` via `Command(resume=...)` before any review comment is posted.

## Architecture

- **`graph.py`** — 4-node `StateGraph`:
  1. `scan_static` — Free deterministic regex checks on added diff lines (hardcoded secrets, bare `except:`, `eval()`, SQL f-strings).
  2. `review_with_llm` — Calls `gemini-3.5-flash-lite` (OpenAI-compatible client) to return structured JSON (`risk_level`, `proposed_comment`).
  3. `human_approval` — Side-effect-free `interrupt()` node that snapshots state to `data/checkpoints.db`.
  4. `post_comment` / `discard_review` — Conditional edge ensuring writes happen *only* after explicit approval (`data/posted_reviews.jsonl`).
- **`cli.py`** — Demonstrates true cross-process pause and resume (`start <pr-id>` → exit → `resume <pr-id> approve|reject`).
- **`test_graph.py`** — 4 offline `pytest` tests verifying static filtering, cross-connection pause/resume, rejection safety, and no duplicate posting.

## Quickstart

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
pytest -v
```

Copy `.env.example` to `.env`, add your API key, then run the two-step pause/resume flow:

```bash
python cli.py start pr-42
python cli.py resume pr-42 approve
```

Testing
