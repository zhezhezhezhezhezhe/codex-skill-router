#!/usr/bin/env python3
"""Manage the explicit local single-user route library."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from validate_route_run import validate_record
from workflow_v1 import (
    ROUTE_ID_PATTERN,
    atomic_write_json,
    load_json,
    utc_now,
    validate_route_recipe,
)


def default_library_root() -> Path:
    return Path.home() / ".codex" / "route-library" / "recommend-skill-workflows"


def route_dir(root: Path, route_id: str) -> Path:
    if not ROUTE_ID_PATTERN.fullmatch(route_id):
        raise ValueError("route_id must match route-<lowercase-slug>")
    return root.expanduser().resolve() / route_id


def event(root: Path, route_id: str, action: str, details: dict) -> None:
    events_path = route_dir(root, route_id) / "events.json"
    events = load_json(events_path) if events_path.exists() else []
    events.append({"at": utc_now(), "action": action, "details": details})
    atomic_write_json(events_path, events)


def verify_recipe_and_run(recipe: dict, recipe_path: Path, run_path: Path) -> list[str]:
    errors = validate_route_recipe(recipe)
    run = load_json(run_path)
    result = validate_record(run, run_path.resolve())
    if not result["valid"]:
        errors.extend(f"run_record: {item}" for item in result["errors"])
    if run.get("status") != "completed":
        errors.append("run_record must be completed")
    if recipe.get("created_from_run_id") != run.get("run_id"):
        errors.append("created_from_run_id must match the completed run record")
    run_sources = {
        step.get("skill", {}).get("source_id"): step.get("skill", {})
        for step in run.get("steps", [])
        if isinstance(step, dict)
    }
    for index, step in enumerate(recipe.get("steps", [])):
        recipe_skill = step.get("skill", {})
        source_id = recipe_skill.get("source_id")
        if source_id not in run_sources:
            errors.append(f"steps[{index}].skill.source_id was not used by run_record")
            continue
        run_skill = run_sources[source_id]
        for field in (
            "name",
            "source_type",
            "source_channel",
            "trust_tier",
            "skill_md_sha256",
        ):
            if recipe_skill.get(field) != run_skill.get(field):
                errors.append(f"steps[{index}].skill.{field} must match run_record")
        used_resources = {
            item.get("path"): item.get("sha256")
            for item in run_skill.get("used_resources", [])
            if isinstance(item, dict)
        }
        for resource_index, resource in enumerate(
            recipe_skill.get("required_resources", [])
        ):
            if used_resources.get(resource.get("path")) != resource.get("sha256"):
                errors.append(
                    f"steps[{index}].skill.required_resources[{resource_index}] "
                    "must match a resource used by run_record"
                )
    return errors


def save_recipe(args: argparse.Namespace) -> dict:
    recipe_path = args.recipe.resolve()
    run_path = args.run_record.resolve()
    recipe = load_json(recipe_path)
    errors = verify_recipe_and_run(recipe, recipe_path, run_path)
    if errors:
        return {"ok": False, "errors": errors}
    destination = route_dir(args.library_root, recipe["route_id"])
    current_path = destination / "route.json"
    if current_path.exists() and not args.update:
        return {"ok": False, "errors": ["route already exists; use --update"]}
    revision = 1
    if current_path.exists():
        current = load_json(current_path)
        revision = int(current.get("revision", 1)) + 1
        atomic_write_json(
            destination / "versions" / f"revision-{current.get('revision', 1)}.json",
            current,
        )
    stored = dict(recipe)
    stored["revision"] = revision
    stored["saved_at"] = utc_now()
    stored["status"] = "active"
    atomic_write_json(current_path, stored)
    event(args.library_root, recipe["route_id"], "save" if revision == 1 else "update", {"revision": revision})
    return {
        "ok": True,
        "route_id": recipe["route_id"],
        "revision": revision,
        "path": str(current_path),
    }


def list_routes(root: Path) -> dict:
    routes = []
    resolved = root.expanduser().resolve()
    if resolved.exists():
        for route_path in sorted(resolved.glob("route-*/route.json")):
            route = load_json(route_path)
            routes.append(
                {
                    "route_id": route.get("route_id"),
                    "name": route.get("name"),
                    "status": route.get("status"),
                    "revision": route.get("revision"),
                    "tags": route.get("tags", []),
                    "path": str(route_path),
                }
            )
    return {"ok": True, "routes": routes}


def show_route(root: Path, route_id: str) -> dict:
    try:
        path = route_dir(root, route_id) / "route.json"
    except ValueError as exc:
        return {"ok": False, "errors": [str(exc)]}
    if not path.exists():
        return {"ok": False, "errors": ["route does not exist"]}
    return {"ok": True, "route": load_json(path), "path": str(path)}


def retire_route(root: Path, route_id: str, reason: str) -> dict:
    try:
        path = route_dir(root, route_id) / "route.json"
    except ValueError as exc:
        return {"ok": False, "errors": [str(exc)]}
    if not path.exists():
        return {"ok": False, "errors": ["route does not exist"]}
    route = load_json(path)
    route["status"] = "retired"
    route["retired_at"] = utc_now()
    route["retired_reason"] = reason
    atomic_write_json(path, route)
    event(root, route_id, "retire", {"reason": reason})
    return {"ok": True, "route_id": route_id, "status": "retired"}


def delete_route(root: Path, route_id: str, confirmation: str) -> dict:
    if confirmation != route_id:
        return {"ok": False, "errors": ["--confirm-route-id must exactly match route_id"]}
    try:
        target = route_dir(root, route_id)
    except ValueError as exc:
        return {"ok": False, "errors": [str(exc)]}
    if not target.exists():
        return {"ok": False, "errors": ["route does not exist"]}
    resolved_root = root.expanduser().resolve()
    target.relative_to(resolved_root)
    shutil.rmtree(target)
    return {"ok": True, "route_id": route_id, "deleted": True}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library-root", type=Path, default=default_library_root())
    parser.add_argument("--pretty", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("--recipe", type=Path, required=True)
    save_parser = subparsers.add_parser("save")
    save_parser.add_argument("--recipe", type=Path, required=True)
    save_parser.add_argument("--run-record", type=Path, required=True)
    save_parser.add_argument("--update", action="store_true")
    subparsers.add_parser("list")
    show_parser = subparsers.add_parser("show")
    show_parser.add_argument("--route-id", required=True)
    retire_parser = subparsers.add_parser("retire")
    retire_parser.add_argument("--route-id", required=True)
    retire_parser.add_argument("--reason", required=True)
    delete_parser = subparsers.add_parser("delete")
    delete_parser.add_argument("--route-id", required=True)
    delete_parser.add_argument("--confirm-route-id", required=True)
    args = parser.parse_args()

    if args.command == "validate":
        errors = validate_route_recipe(load_json(args.recipe))
        result = {"ok": not errors, "errors": errors}
    elif args.command == "save":
        result = save_recipe(args)
    elif args.command == "list":
        result = list_routes(args.library_root)
    elif args.command == "show":
        result = show_route(args.library_root, args.route_id)
    elif args.command == "retire":
        result = retire_route(args.library_root, args.route_id, args.reason)
    else:
        result = delete_route(args.library_root, args.route_id, args.confirm_route_id)
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
