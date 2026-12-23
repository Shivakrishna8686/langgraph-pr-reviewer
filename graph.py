import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, TypedDict

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from openai import OpenAI

load_dotenv()

MODEL = os.environ.get("MODEL", "gemini-3.5-flash-lite")
CHECKPOINT_DB = Path("./data/checkpoints.db").resolve()
POSTED_LOG = Path("./data/posted_reviews.jsonl").resolve()


class ReviewState(TypedDict):
    pr_id: str
    diff_text: str
    static_flags: list[str]
    risk_level: Literal["low", "medium", "high"]
    proposed_comment: str
    decision: str
    final_status: str


# --- Node 1: Free, deterministic static checks before calling the LLM ---
STATIC_RULES = [
    (r"(?i)(api_key|secret|password)\s*=\s*['\"][^'\"]+['\"]", "Possible hardcoded secret"),
    (r"except\s*:", "Bare except clause swallows errors"),
    (r"\beval\s*\(", "Unsafe eval() call"),
    (r"f['\"]SELECT .*\{", "Possible SQL injection via f-string"),
]


def scan_static(state: ReviewState) -> dict:
    added_lines = [
        line[1:] for line in state["diff_text"].splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    flags = []
    for pattern, message in STATIC_RULES:
        if any(re.search(pattern, line) for line in added_lines):
            flags.append(message)
    return {"static_flags": flags}


# --- Node 2: LLM review (structured JSON) ---
REVIEW_PROMPT = (
    "You are a concise senior code reviewer. Analyze the git diff and any static "
    "scanner flags. Respond with valid JSON only:\n"
    '{"risk_level": "low"|"medium"|"high", "proposed_comment": "2-4 sentence review comment"}'
)


def review_with_llm(state: ReviewState) -> dict:
    client = OpenAI()
    user_content = (
        f"PR: {state['pr_id']}\n"
        f"Static flags: {state['static_flags'] or ['none']}\n\n"
        f"Diff:\n{state['diff_text']}"
    )
    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": REVIEW_PROMPT},
            {"role": "user", "content": user_content},
        ],
    )
    raw = (resp.choices[0].message.content or "{}").strip()
    data = json.loads(raw)
    risk = data.get("risk_level", "medium")
    if risk not in ("low", "medium", "high"):
        risk = "medium"
    comment = str(data.get("proposed_comment", "Please review changes carefully.")).strip()
    return {"risk_level": risk, "proposed_comment": comment}


# --- Node 3: Human approval pause (NO side effects in this node!) ---
def human_approval(state: ReviewState) -> dict:
    # Pauses execution, writes checkpoint to SQLite, and returns payload under __interrupt__
    decision = interrupt({
        "pr_id": state["pr_id"],
        "risk_level": state["risk_level"],
        "static_flags": state["static_flags"],
        "proposed_comment": state["proposed_comment"],
        "prompt": "Approve posting this PR comment? ('approve' or 'reject')",
    })
    return {"decision": str(decision).strip().lower()}


def route_after_approval(state: ReviewState) -> str:
    return "post_comment" if state.get("decision") == "approve" else "discard_review"


# --- Node 4a: Side effect runs ONLY after approval ---
def post_comment(state: ReviewState) -> dict:
    POSTED_LOG.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pr_id": state["pr_id"],
        "risk_level": state["risk_level"],
        "comment": state["proposed_comment"],
    }
    with POSTED_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return {"final_status": "posted"}


# --- Node 4b: Clean rejection path ---
def discard_review(state: ReviewState) -> dict:
    return {"final_status": "rejected"}


def build_graph(checkpointer):
    builder = StateGraph(ReviewState)
    builder.add_node("scan_static", scan_static)
    builder.add_node("review_with_llm", review_with_llm)
    builder.add_node("human_approval", human_approval)
    builder.add_node("post_comment", post_comment)
    builder.add_node("discard_review", discard_review)

    builder.add_edge(START, "scan_static")
    builder.add_edge("scan_static", "review_with_llm")
    builder.add_edge("review_with_llm", "human_approval")
    builder.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {"post_comment": "post_comment", "discard_review": "discard_review"},
    )
    builder.add_edge("post_comment", END)
    builder.add_edge("discard_review", END)

    return builder.compile(checkpointer=checkpointer)