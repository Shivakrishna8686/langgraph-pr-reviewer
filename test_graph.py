import json
import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

import graph

RISKY_DIFF = """diff --git a/auth.py b/auth.py
+++ b/auth.py
@@ -1,4 +1,6 @@
-api_key = "old_removed_secret"
+query = f"SELECT * FROM users WHERE name = '{username}'"
+try:
+    return db.execute(query)
+except:
+    return None
"""


def fake_review_node(state):
    return {
        "risk_level": "high",
        "proposed_comment": "Use parameterized SQL queries and catch specific exceptions.",
    }


@pytest.fixture
def isolated_graph(tmp_path, monkeypatch):
    ckpt_db = tmp_path / "checkpoints.db"
    posted_log = tmp_path / "posted_reviews.jsonl"
    monkeypatch.setattr(graph, "CHECKPOINT_DB", ckpt_db.resolve())
    monkeypatch.setattr(graph, "POSTED_LOG", posted_log.resolve())
    monkeypatch.setattr(graph, "review_with_llm", fake_review_node)
    return {"ckpt_db": ckpt_db, "posted_log": posted_log}


def _initial_state(pr_id: str, repo: str = "", pr_number: int | None = None) -> dict:
    return {
        "pr_id": pr_id,
        "repo": repo,
        "pr_number": pr_number,
        "diff_text": RISKY_DIFF,
        "static_flags": [],
        "risk_level": "medium",
        "proposed_comment": "",
        "decision": "",
        "final_status": "",
        "comment_url": "",
    }


def test_static_scanner_ignores_removed_lines():
    out = graph.scan_static(_initial_state("pr-1"))
    assert "Bare except clause swallows errors" in out["static_flags"]
    assert "Possible SQL injection via f-string" in out["static_flags"]
    assert "Possible hardcoded secret" not in out["static_flags"]


def test_pause_and_approve_across_separate_connections(isolated_graph):
    ckpt = str(isolated_graph["ckpt_db"])
    posted_log = isolated_graph["posted_log"]
    cfg = {"configurable": {"thread_id": "pr-101"}}

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        res1 = app.invoke(_initial_state("pr-101"), config=cfg)

    assert "__interrupt__" in res1
    assert res1["__interrupt__"][0].value["risk_level"] == "high"
    assert not posted_log.exists()

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        res2 = app.invoke(Command(resume="approve"), config=cfg)

    assert res2["final_status"] == "posted"
    lines = posted_log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["pr_id"] == "pr-101"


def test_pause_and_reject_never_posts_comment(isolated_graph):
    ckpt = str(isolated_graph["ckpt_db"])
    posted_log = isolated_graph["posted_log"]
    cfg = {"configurable": {"thread_id": "pr-102"}}

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        res1 = app.invoke(_initial_state("pr-102"), config=cfg)
        assert "__interrupt__" in res1

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        res2 = app.invoke(Command(resume="reject"), config=cfg)

    assert res2["final_status"] == "rejected"
    assert not posted_log.exists()


def test_resuming_finished_thread_does_not_duplicate_post(isolated_graph):
    ckpt = str(isolated_graph["ckpt_db"])
    posted_log = isolated_graph["posted_log"]
    cfg = {"configurable": {"thread_id": "pr-103"}}

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        app.invoke(_initial_state("pr-103"), config=cfg)
        app.invoke(Command(resume="approve"), config=cfg)
        app.invoke(Command(resume="approve"), config=cfg)

    lines = posted_log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_approve_posts_to_github_when_repo_and_pr_set(isolated_graph, monkeypatch):
    calls = []

    def fake_post(repo, pr_number, body, token=None):
        calls.append({"repo": repo, "pr_number": pr_number, "body": body})
        return {"html_url": f"https://github.com/{repo}/pull/{pr_number}#issuecomment-999"}

    monkeypatch.setattr(graph, "post_pr_comment", fake_post)

    ckpt = str(isolated_graph["ckpt_db"])
    posted_log = isolated_graph["posted_log"]
    cfg = {"configurable": {"thread_id": "acme__demo__pr-7"}}

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        res1 = app.invoke(_initial_state("acme__demo__pr-7", "acme/demo", 7), config=cfg)
        assert "__interrupt__" in res1
        assert calls == []  # Must NOT call GitHub before approval

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        res2 = app.invoke(Command(resume="approve"), config=cfg)

    assert len(calls) == 1
    assert calls[0]["repo"] == "acme/demo"
    assert calls[0]["pr_number"] == 7
    assert "risk: high" in calls[0]["body"]
    assert res2["comment_url"].endswith("#issuecomment-999")
    record = json.loads(posted_log.read_text(encoding="utf-8").splitlines()[0])
    assert record["target"] == "github"


def test_reject_never_calls_github_api(isolated_graph, monkeypatch):
    calls = []

    def fake_post(repo, pr_number, body, token=None):
        calls.append((repo, pr_number, body))
        return {"html_url": "https://example.com/should-not-happen"}

    monkeypatch.setattr(graph, "post_pr_comment", fake_post)

    ckpt = str(isolated_graph["ckpt_db"])
    cfg = {"configurable": {"thread_id": "acme__demo__pr-8"}}

    with SqliteSaver.from_conn_string(ckpt) as saver:
        app = graph.build_graph(saver)
        app.invoke(_initial_state("acme__demo__pr-8", "acme/demo", 8), config=cfg)
        res2 = app.invoke(Command(resume="reject"), config=cfg)

    assert res2["final_status"] == "rejected"
    assert calls == []