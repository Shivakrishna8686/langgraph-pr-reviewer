import argparse
import json
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from github_client import fetch_pr_diff
from graph import CHECKPOINT_DB, build_graph

SAMPLE_DIFF = """diff --git a/auth.py b/auth.py
+++ b/auth.py
@@ -10,6 +10,11 @@
 def login(username, password):
+    query = f"SELECT * FROM users WHERE name = '{username}'"
+    try:
+        return db.execute(query)
+    except:
+        return None
"""


def main():
    parser = argparse.ArgumentParser(description="Stateful LangGraph PR Reviewer")
    sub = parser.add_subparsers(dest="action", required=True)

    start_p = sub.add_parser("start", help="Start a review (sample or real GitHub PR)")
    start_p.add_argument("pr_id", nargs="?", default="pr-42", help="Sample PR ID")
    start_p.add_argument("--repo", default="", help="GitHub repo as owner/repo")
    start_p.add_argument("--pr", type=int, default=None, help="GitHub PR number")

    resume_p = sub.add_parser("resume", help="Resume a paused review thread")
    resume_p.add_argument("thread_id", help="Thread ID printed by start")
    resume_p.add_argument("decision", choices=["approve", "reject"])

    args = parser.parse_args()

    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(CHECKPOINT_DB)) as checkpointer:
        app = build_graph(checkpointer)

        if args.action == "start":
            if args.repo and args.pr is not None:
                thread_id = f"{args.repo.replace('/', '__')}__pr-{args.pr}"
                print(f"Fetching diff from GitHub: {args.repo}#{args.pr} ...")
                diff_text = fetch_pr_diff(args.repo, args.pr)
                repo = args.repo
                pr_number = args.pr
            elif args.repo or args.pr is not None:
                parser.error("Provide both --repo owner/repo and --pr <number> together.")
                return
            else:
                thread_id = args.pr_id
                diff_text = SAMPLE_DIFF
                repo = ""
                pr_number = None

            config = {"configurable": {"thread_id": thread_id}}
            result = app.invoke(
                {
                    "pr_id": thread_id,
                    "repo": repo,
                    "pr_number": pr_number,
                    "diff_text": diff_text,
                    "static_flags": [],
                    "risk_level": "medium",
                    "proposed_comment": "",
                    "decision": "",
                    "final_status": "",
                    "comment_url": "",
                },
                config=config,
            )
            if "__interrupt__" in result:
                payload = result["__interrupt__"][0].value
                print("\n=== PAUSED FOR HUMAN APPROVAL (saved to SQLite) ===")
                print(json.dumps(payload, indent=2))
                print("\nProcess exiting now. Resume anytime with:")
                print(f"  python cli.py resume {thread_id} approve")
                print(f"  python cli.py resume {thread_id} reject")
            else:
                print("Finished:", result["final_status"])

        elif args.action == "resume":
            config = {"configurable": {"thread_id": args.thread_id}}
            result = app.invoke(Command(resume=args.decision), config=config)
            print(f"\n=== RESUMED {args.thread_id} ===")
            print(f"Decision:     {result['decision']}")
            print(f"Final status: {result['final_status']}")
            if result.get("comment_url"):
                print(f"Comment URL:  {result['comment_url']}")


if __name__ == "__main__":
    main()