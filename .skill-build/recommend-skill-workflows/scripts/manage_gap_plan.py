#!/usr/bin/env python3
"""Validate and record explicit approvals for controlled gap resolution."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from workflow_v1 import atomic_write_json, load_json, utc_now, validate_gap_plan


def find_gap(plan: dict, gap_id: str) -> dict | None:
    return next((gap for gap in plan.get("gaps", []) if gap.get("id") == gap_id), None)


def approve(plan: dict, gap_id: str, scope: str) -> dict:
    gap = find_gap(plan, gap_id)
    if not gap:
        return {"ok": False, "errors": ["gap does not exist"]}
    resolution = gap["resolution"]
    if resolution["status"] != "proposed":
        return {"ok": False, "errors": ["only proposed actions can be approved"]}
    resolution["approval"] = {
        "action": resolution["action"],
        "target": resolution["target"],
        "scope": scope,
        "approved_at": utc_now(),
    }
    if scope != resolution["scope"]:
        return {"ok": False, "errors": ["approval scope must exactly match proposed scope"]}
    resolution["status"] = "approved"
    return {"ok": True, "gap_id": gap_id, "status": "approved"}


def finish(plan: dict, gap_id: str, status: str, result_ref: str | None, reason: str | None) -> dict:
    gap = find_gap(plan, gap_id)
    if not gap:
        return {"ok": False, "errors": ["gap does not exist"]}
    resolution = gap["resolution"]
    if status in {"completed", "failed"} and resolution["status"] != "approved":
        return {"ok": False, "errors": ["action must be approved before execution result is recorded"]}
    if status == "completed":
        if not result_ref or not Path(result_ref).exists():
            return {"ok": False, "errors": ["completed action requires an existing result reference"]}
        resolution["result_refs"] = [str(Path(result_ref).resolve())]
    elif status == "failed":
        if not reason:
            return {"ok": False, "errors": ["failed action requires a reason"]}
        resolution["failure_reason"] = reason
    elif status == "declined":
        if not reason:
            return {"ok": False, "errors": ["declined action requires a reason"]}
        resolution["decline_reason"] = reason
    resolution["status"] = status
    return {"ok": True, "gap_id": gap_id, "status": status}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--pretty", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("validate")
    approve_parser = subparsers.add_parser("approve")
    approve_parser.add_argument("--gap-id", required=True)
    approve_parser.add_argument("--scope", required=True)
    complete_parser = subparsers.add_parser("complete")
    complete_parser.add_argument("--gap-id", required=True)
    complete_parser.add_argument("--result-ref", required=True)
    fail_parser = subparsers.add_parser("fail")
    fail_parser.add_argument("--gap-id", required=True)
    fail_parser.add_argument("--reason", required=True)
    decline_parser = subparsers.add_parser("decline")
    decline_parser.add_argument("--gap-id", required=True)
    decline_parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    plan = load_json(args.plan)
    errors = validate_gap_plan(plan)
    if errors:
        result = {"ok": False, "errors": errors}
    elif args.command == "validate":
        result = {"ok": True, "plan_id": plan["plan_id"]}
    elif args.command == "approve":
        result = approve(plan, args.gap_id, args.scope)
    elif args.command == "complete":
        result = finish(plan, args.gap_id, "completed", args.result_ref, None)
    elif args.command == "fail":
        result = finish(plan, args.gap_id, "failed", None, args.reason)
    else:
        result = finish(plan, args.gap_id, "declined", None, args.reason)
    if result["ok"] and args.command != "validate":
        post_errors = validate_gap_plan(plan)
        if post_errors:
            result = {"ok": False, "errors": post_errors}
        else:
            plan["updated_at"] = utc_now()
            atomic_write_json(args.plan, plan)
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
