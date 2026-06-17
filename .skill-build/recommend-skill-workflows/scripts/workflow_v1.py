#!/usr/bin/env python3
"""Shared deterministic contracts for recommend-skill-workflows v1."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROUTE_RECIPE_VERSION = "1.0"
GAP_PLAN_VERSION = "1.0"
ROUTE_ID_PATTERN = re.compile(r"^route-[a-z0-9]+(?:-[a-z0-9]+)*$")
PLAN_ID_PATTERN = re.compile(r"^gap-[a-z0-9]+(?:-[a-z0-9]+)*$")
SAFE_STATUSES = {"active", "retired"}
TRUST_TIERS = {"local", "curated", "unknown"}
BANNED_FIELD_NAMES = {
    "credential",
    "credentials",
    "password",
    "secret",
    "secrets",
    "token",
    "tokens",
    "api_key",
    "api_keys",
    "raw_sensitive_content",
}
GAP_ACTIONS = {
    "method": {"reuse_skill", "create_skill"},
    "tool": {"install_tool"},
    "permission": {"request_authorization"},
    "information": {"request_information"},
    "decision": {"request_decision"},
}
GAP_IMPACTS = {"must", "recommended", "optional"}
RESOLUTION_STATUSES = {"proposed", "approved", "completed", "failed", "declined"}


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def valid_sha256(value: Any) -> bool:
    return (
        nonempty_string(value)
        and len(value) == 64
        and all(character in "0123456789abcdefABCDEF" for character in value)
    )


def valid_timestamp(value: Any) -> bool:
    if not nonempty_string(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def find_banned_fields(value: Any, path: str) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            key_text = str(key)
            if key_text.casefold() in BANNED_FIELD_NAMES:
                found.append(f"{path}.{key_text}")
            found.extend(find_banned_fields(nested, f"{path}.{key_text}"))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            found.extend(find_banned_fields(nested, f"{path}[{index}]"))
    return found


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        temporary = Path(temporary_name)
        if temporary.exists():
            temporary.unlink()


def validate_skill_baseline(skill: Any, label: str, errors: list[str]) -> None:
    if not isinstance(skill, dict):
        errors.append(f"{label} must be an object")
        return
    for field in ("name", "source_id", "source_type", "source_channel"):
        if not nonempty_string(skill.get(field)):
            errors.append(f"{label}.{field} must be a non-empty string")
    if not valid_sha256(skill.get("skill_md_sha256")):
        errors.append(f"{label}.skill_md_sha256 must be a SHA-256 value")
    if skill.get("trust_tier") not in TRUST_TIERS:
        errors.append(f"{label}.trust_tier is invalid")
    resources = skill.get("required_resources", [])
    if not isinstance(resources, list):
        errors.append(f"{label}.required_resources must be a list")
    else:
        for index, resource in enumerate(resources):
            resource_label = f"{label}.required_resources[{index}]"
            if not isinstance(resource, dict):
                errors.append(f"{resource_label} must be an object")
                continue
            if not nonempty_string(resource.get("path")) or not valid_sha256(
                resource.get("sha256")
            ):
                errors.append(f"{resource_label} requires path and SHA-256")
            elif not Path(resource["path"]).is_absolute():
                errors.append(f"{resource_label}.path must be absolute")


def validate_condition(condition: Any, label: str, errors: list[str]) -> None:
    if condition is None:
        return
    if not isinstance(condition, dict):
        errors.append(f"{label} must be an object or null")
        return
    if not nonempty_string(condition.get("description")):
        errors.append(f"{label}.description must be a non-empty string")
    if condition.get("default") not in {"run", "skip", "ask"}:
        errors.append(f"{label}.default must be run, skip, or ask")


def validate_route_recipe(recipe: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(recipe, dict):
        return ["route recipe must be an object"]
    for banned_field in find_banned_fields(recipe, "recipe"):
        errors.append(f"{banned_field} is not allowed in a route recipe")
    if recipe.get("version") != ROUTE_RECIPE_VERSION:
        errors.append(f"version must be {ROUTE_RECIPE_VERSION}")
    route_id = recipe.get("route_id")
    if not nonempty_string(route_id) or not ROUTE_ID_PATTERN.fullmatch(route_id):
        errors.append("route_id must match route-<lowercase-slug>")
    for field in (
        "name",
        "goal_pattern",
        "applicable_when",
        "not_applicable_when",
        "completion_condition",
        "created_from_run_id",
        "retrospective_summary",
    ):
        if not nonempty_string(recipe.get(field)):
            errors.append(f"{field} must be a non-empty string")
    if recipe.get("reviewed") is not True:
        errors.append("reviewed must be true")
    if not valid_timestamp(recipe.get("reviewed_at")):
        errors.append("reviewed_at must be an ISO-8601 timestamp")
    if recipe.get("status", "active") not in SAFE_STATUSES:
        errors.append("status must be active or retired")
    for field in ("known_gaps", "known_limitations", "tags"):
        if not isinstance(recipe.get(field), list):
            errors.append(f"{field} must be a list")
    steps = recipe.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("steps must be a non-empty list")
        return errors
    step_ids: set[str] = set()
    for index, step in enumerate(steps):
        label = f"steps[{index}]"
        if not isinstance(step, dict):
            errors.append(f"{label} must be an object")
            continue
        step_id = step.get("id")
        if not nonempty_string(step_id):
            errors.append(f"{label}.id must be a non-empty string")
        elif step_id in step_ids:
            errors.append(f"{label}.id must be unique")
        else:
            step_ids.add(step_id)
        if not isinstance(step.get("required"), bool):
            errors.append(f"{label}.required must be boolean")
        for field in (
            "name",
            "responsibility",
            "input_contract",
            "output_contract",
            "completion_condition",
        ):
            if not nonempty_string(step.get(field)):
                errors.append(f"{label}.{field} must be a non-empty string")
        failure_policy = step.get("failure_policy")
        if failure_policy not in {"stop", "skip"}:
            errors.append(f"{label}.failure_policy must be stop or skip")
        if step.get("required") is True and failure_policy != "stop":
            errors.append(f"{label} required step failure_policy must be stop")
        validate_condition(step.get("condition"), f"{label}.condition", errors)
        validate_skill_baseline(step.get("skill"), f"{label}.skill", errors)
    return errors


def validate_gap_plan(plan: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(plan, dict):
        return ["gap plan must be an object"]
    for banned_field in find_banned_fields(plan, "plan"):
        errors.append(f"{banned_field} is not allowed in a gap plan")
    if plan.get("version") != GAP_PLAN_VERSION:
        errors.append(f"version must be {GAP_PLAN_VERSION}")
    plan_id = plan.get("plan_id")
    if not nonempty_string(plan_id) or not PLAN_ID_PATTERN.fullmatch(plan_id):
        errors.append("plan_id must match gap-<lowercase-slug>")
    if not nonempty_string(plan.get("goal")):
        errors.append("goal must be a non-empty string")
    if not valid_timestamp(plan.get("created_at")):
        errors.append("created_at must be an ISO-8601 timestamp")
    gaps = plan.get("gaps")
    if not isinstance(gaps, list) or not gaps:
        errors.append("gaps must be a non-empty list")
        return errors
    gap_ids: set[str] = set()
    for index, gap in enumerate(gaps):
        label = f"gaps[{index}]"
        if not isinstance(gap, dict):
            errors.append(f"{label} must be an object")
            continue
        gap_id = gap.get("id")
        if not nonempty_string(gap_id):
            errors.append(f"{label}.id must be a non-empty string")
        elif gap_id in gap_ids:
            errors.append(f"{label}.id must be unique")
        else:
            gap_ids.add(gap_id)
        gap_type = gap.get("type")
        if gap_type not in GAP_ACTIONS:
            errors.append(f"{label}.type is invalid")
        if gap.get("impact") not in GAP_IMPACTS:
            errors.append(f"{label}.impact is invalid")
        if not nonempty_string(gap.get("description")):
            errors.append(f"{label}.description must be a non-empty string")
        resolution = gap.get("resolution")
        if not isinstance(resolution, dict):
            errors.append(f"{label}.resolution must be an object")
            continue
        action = resolution.get("action")
        if gap_type in GAP_ACTIONS and action not in GAP_ACTIONS[gap_type]:
            errors.append(f"{label}.resolution.action is not allowed for {gap_type}")
        for field in ("target", "scope"):
            if not nonempty_string(resolution.get(field)):
                errors.append(f"{label}.resolution.{field} must be non-empty")
        if resolution.get("requires_approval") is not True:
            errors.append(f"{label}.resolution.requires_approval must be true")
        status = resolution.get("status")
        if status not in RESOLUTION_STATUSES:
            errors.append(f"{label}.resolution.status is invalid")
        approval = resolution.get("approval")
        if status in {"approved", "completed", "failed"}:
            if not isinstance(approval, dict):
                errors.append(f"{label}.resolution.approval is required")
            else:
                if approval.get("action") != action:
                    errors.append(f"{label}.resolution.approval.action must match")
                if approval.get("target") != resolution.get("target"):
                    errors.append(f"{label}.resolution.approval.target must match")
                if approval.get("scope") != resolution.get("scope"):
                    errors.append(f"{label}.resolution.approval.scope must match")
                if not valid_timestamp(approval.get("approved_at")):
                    errors.append(
                        f"{label}.resolution.approval.approved_at is invalid"
                    )
        result_refs = resolution.get("result_refs", [])
        if not isinstance(result_refs, list):
            errors.append(f"{label}.resolution.result_refs must be a list")
        if status == "completed" and not result_refs:
            errors.append(f"{label}.resolution.result_refs required when completed")
        if status == "completed" and isinstance(result_refs, list):
            for result_index, result_ref in enumerate(result_refs):
                if not nonempty_string(result_ref) or not Path(result_ref).is_absolute():
                    errors.append(
                        f"{label}.resolution.result_refs[{result_index}] "
                        "must be an absolute path"
                    )
                elif not Path(result_ref).exists():
                    errors.append(
                        f"{label}.resolution.result_refs[{result_index}] does not exist"
                    )
        if status == "failed" and not nonempty_string(resolution.get("failure_reason")):
            errors.append(f"{label}.resolution.failure_reason required when failed")
    return errors
