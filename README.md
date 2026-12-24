# langgraph-pr-reviewer

![CI](https://github.com/Shivakrishna8686/langgraph-pr-reviewer/actions/workflows/ci.yml/badge.svg)

Stateful **LangGraph** Pull Request reviewer with deterministic static diff scanning, SQLite-backed cross-process human-in-the-loop approval (`interrupt` / `Command(resume=...)`), and real **GitHub REST API** integration.

## Architecture

1. **`scan_static`** - deterministic regex checks on **added (`+`) diff lines only** (ignores removed lines): hardcoded secrets, bare `except:`, `eval()`, and SQL f-strings.
2. **`review_with_llm`** - structured JSON review (`risk_level` + `proposed_comment`) via OpenAI-compatible Gemini endpoint (`gemini-3.5-flash-lite`).
3. **`human_approval`** - side-effect-free `interrupt()` node that persists state to SQLite (`data/checkpoints.db`) and exits cleanly.
4. **`post_comment` / `discard_review`** - conditional execution:
   - `approve`: posts the formatted review comment to GitHub (when `--repo` and `--pr` are set) and logs the result to `data/posted_reviews.jsonl`.
   - `reject`: makes **no GitHub API call** and closes the thread safely.

## Verified Live Run

End-to-end test against real Pull Request `Shivakrishna8686/langgraph-pr-reviewer#1`:
- Fetched live diff via `github_client.py` (`urllib.request`, zero extra dependencies)
- Paused to SQLite with `risk_level: "low"` and `static_flags: []`
- Resumed in a separate process with `approve` and posted comment:
  [PR #1 Review Comment](https://github.com/Shivakrishna8686/langgraph-pr-reviewer/pull/1#issuecomment-8022020159)

## Setup

```powershell
cd "D:\AI Project\langgraph-pr-reviewer"
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create a local `.env` (never commit it):

```env
OPENAI_API_KEY=<your-gemini-api-key>
OPENAI_BASE_URL=[https://generativelanguage.googleapis.com/v1beta/openai/](https://generativelanguage.googleapis.com/v1beta/openai/)
MODEL=gemini-3.5-flash-lite
GITHUB_TOKEN=<fine-grained-token-with-pull-requests-read-write>
```

## Usage

### Real GitHub Pull Request

```powershell
# 1. Fetch diff, scan, review with LLM, and pause to SQLite
python cli.py start --repo Shivakrishna8686/langgraph-pr-reviewer --pr 1

# 2. Resume later in a separate process (approve posts to GitHub; reject discards)
python cli.py resume Shivakrishna8686__langgraph-pr-reviewer__pr-1 approve
```

### Offline Sample Mode

```powershell
python cli.py start pr-42
python cli.py resume pr-42 approve
```

## Tests

```powershell
pytest -v
```

`test_graph.py` runs **6 offline pytest tests** (no LLM or GitHub tokens required):
- Static scanner ignores removed (`-`) diff lines
- Cross-connection SQLite pause/approve
- Rejection never posts or logs
- Resuming a finished thread never duplicate-posts
- Mocked GitHub API is called only after approval
- Rejection never invokes the GitHub API