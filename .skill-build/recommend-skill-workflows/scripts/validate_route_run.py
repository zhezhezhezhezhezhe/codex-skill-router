#!/usr/bin/env python3
"""Validate a Route Run Record v0.1 without executing or modifying the run."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


VERSION = "0.1"
RUN_ID_PATTERN = re.compile(r"^rr-\d{8}T\d{6}Z-[0-9a-f]{8}$")
RUN_STATES = {"pending", "running", "completed", "blocked", "failed"}
STEP_STATES = {"pending", "running", "completed", "skipped", "blocked", "failed"}
VERIFY_STATES = {"pending", "passed", "failed", "not_required"}
CONSEQUENTIAL_ACTIONS = {
    "install",
    "authorize",
    "delete",
    "publish",
    "external_write",
}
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
RUN_TRANSITIONS = {
    "pending": {"running", "blocked"},
    "running": {"completed", "blocked", "failed"},
    "blocked": set(),
    "failed": set(),
    "completed": set(),
}
STEP_TRANSITIONS = {
    "pending": {"running", "skipped", "blocked"},
    "running": {"completed", "blocked", "failed"},
    "skipped": set(),
    "blocked": set(),
    "failed": set(),
    "completed": set(),
}


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def valid_sha256(value: Any) -> bool:
    return (
        nonempty_string(value)
        and len(value) == 64
        and all(character in "0123456789abcdefABCDEF" for character in value)
    )


def find_banned_fields(value: Any, path: str = "record") -> list[str]:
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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def parse_timestamp(value: Any) -> bool:
    if not nonempty_string(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def timestamp_value(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def resolve_ref(record_dir: Path, ref: str) -> Path:
    path = Path(ref)
    if not path.is_absolute():
        path = record_dir / path
    return path.resolve()


def validate_history(
    history: Any,
    current: Any,
    allowed_states: set[str],
    transitions: dict[str, set[str]],
    label: str,
    errors: list[str],
) -> None:
    if not isinstance(history, list) or not history:
        errors.append(f"{label}.status_history must be a non-empty list")
        return
    states: list[str] = []
    timestamps: list[datetime] = []
    for index, event in enumerate(history):
        if not isinstance(event, dict):
            errors.append(f"{label}.status_history[{index}] must be an object")
            continue
        state = event.get("status")
        if state not in allowed_states:
            errors.append(f"{label}.status_history[{index}].status is invalid")
        else:
            states.append(state)
        if not parse_timestamp(event.get("at")):
            errors.append(f"{label}.status_history[{index}].at is invalid")
        else:
            timestamps.append(timestamp_value(event["at"]))
    for previous, following in zip(states, states[1:]):
        if following not in transitions.get(previous, set()):
            errors.append(f"{label} has illegal status transition {previous}->{following}")
    for previous, following in zip(timestamps, timestamps[1:]):
        if following < previous:
            errors.append(f"{label}.status_history timestamps must be chronological")
    if states and current != states[-1]:
        errors.append(f"{label}.status must match the final status_history event")


def validate_refs(
    refs: Any,
    record_dir: Path,
    label: str,
    errors: list[str],
    require_nonempty: bool = False,
) -> None:
    if not isinstance(refs, list):
        errors.append(f"{label} must be a list")
        return
    if require_nonempty and not refs:
        errors.append(f"{label} must contain at least one evidence reference")
    for index, ref in enumerate(refs):
        if not nonempty_string(ref):
            errors.append(f"{label}[{index}] must be a non-empty path")
            continue
        if not resolve_ref(record_dir, ref).exists():
            errors.append(f"{label}[{index}] does not exist: {ref}")


def validate_skill_identity(
    identity: Any,
    label: str,
    errors: list[str],
) -> None:
    if not isinstance(identity, dict):
        errors.append(f"{label} must be an object")
        return
    for field in (
        "name",
        "source_id",
        "source_type",
        "source_channel",
        "trust_tier",
        "skill_md_path",
    ):
        if not nonempty_string(identity.get(field)):
            errors.append(f"{label}.{field} must be a non-empty string")
    if identity.get("trust_tier") not in {"local", "curated", "unknown"}:
        errors.append(f"{label}.trust_tier is invalid")
    expected_hash = identity.get("skill_md_sha256")
    if not valid_sha256(expected_hash):
        errors.append(f"{label}.skill_md_sha256 must be a SHA-256 value")
    catalog_issues = identity.get("catalog_issues")
    if not isinstance(catalog_issues, list):
        errors.append(f"{label}.catalog_issues must be a list")
    elif any(
        nonempty_string(issue)
        and (
            issue.startswith("duplicate_source_id:")
            or issue.startswith("normalized_source_id_conflict:")
        )
        for issue in catalog_issues
    ):
        errors.append(f"{label} contains an ambiguous source_id conflict")
    path_value = identity.get("skill_md_path")
    if nonempty_string(path_value):
        path = Path(path_value)
        if not path.is_absolute():
            errors.append(f"{label}.skill_md_path must be absolute")
        elif not path.exists():
            errors.append(f"{label}.skill_md_path does not exist: {path_value}")
        elif nonempty_string(expected_hash) and sha256_file(path) != expected_hash.upper():
            errors.append(f"{label}.skill_md_sha256 does not match current file")
    resources = identity.get("used_resources", [])
    if not isinstance(resources, list):
        errors.append(f"{label}.used_resources must be a list")
        return
    for index, resource in enumerate(resources):
        resource_label = f"{label}.used_resources[{index}]"
        if not isinstance(resource, dict):
            errors.append(f"{resource_label} must be an object")
            continue
        path_value = resource.get("path")
        expected_hash = resource.get("sha256")
        if not nonempty_string(path_value) or not valid_sha256(expected_hash):
            errors.append(f"{resource_label} requires path and sha256")
            continue
        path = Path(path_value)
        if not path.is_absolute():
            errors.append(f"{resource_label}.path must be absolute")
        elif not path.exists():
            errors.append(f"{resource_label}.path does not exist: {path_value}")
        elif sha256_file(path) != expected_hash.upper():
            errors.append(f"{resource_label}.sha256 does not match current file")


def validate_approval_links(
    step: dict[str, Any],
    approvals: dict[str, dict[str, Any]],
    label: str,
    errors: list[str],
) -> None:
    actions = step.get("consequential_actions", [])
    if not isinstance(actions, list):
        errors.append(f"{label}.consequential_actions must be a list")
        return
    for index, action in enumerate(actions):
        action_label = f"{label}.consequential_actions[{index}]"
        if not isinstance(action, dict):
            errors.append(f"{action_label} must be an object")
            continue
        action_type = action.get("action")
        target = action.get("target")
        approval_id = action.get("approval_id")
        if action_type not in CONSEQUENTIAL_ACTIONS or not nonempty_string(target):
            errors.append(f"{action_label} requires a supported action and target")
            continue
        approval = approvals.get(approval_id)
        if not approval:
            errors.append(f"{action_label} requires a separate matching approval")
            continue
        if approval.get("action") != action_type or approval.get("target") != target:
            errors.append(f"{action_label} approval scope does not match action and target")


def validate_record(record: Any, record_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    record_dir = record_path.parent
    if not isinstance(record, dict):
        return {"valid": False, "errors": ["route run record must be an object"]}
    for banned_field in find_banned_fields(record):
        errors.append(f"{banned_field} is not allowed in a route run record")

    if not nonempty_string(record.get("run_id")) or not RUN_ID_PATTERN.fullmatch(
        record.get("run_id", "")
    ):
        errors.append("run_id must match rr-<UTC YYYYMMDDTHHMMSSZ>-<8 lowercase hex>")
    if not nonempty_string(record.get("goal")):
        errors.append("goal must be a non-empty string")
    if record.get("version") != VERSION:
        errors.append(f"version must be {VERSION}")
    if not parse_timestamp(record.get("created_at")):
        errors.append("created_at must be an ISO-8601 timestamp")
    status = record.get("status")
    if status not in RUN_STATES:
        errors.append("status is invalid")
    validate_history(
        record.get("status_history"),
        status,
        RUN_STATES,
        RUN_TRANSITIONS,
        "run",
        errors,
    )

    consent = record.get("recording_consent")
    if not isinstance(consent, dict) or consent.get("confirmed") is not True:
        errors.append("recording_consent.confirmed must be true")
    elif not parse_timestamp(consent.get("confirmed_at")):
        errors.append("recording_consent.confirmed_at must be an ISO-8601 timestamp")
    if isinstance(consent, dict) and consent.get("scope") != "route_run_record":
        errors.append("recording_consent.scope must be route_run_record")

    approvals_list = record.get("approvals", [])
    approvals: dict[str, dict[str, Any]] = {}
    if not isinstance(approvals_list, list):
        errors.append("approvals must be a list")
    else:
        for index, approval in enumerate(approvals_list):
            label = f"approvals[{index}]"
            if not isinstance(approval, dict):
                errors.append(f"{label} must be an object")
                continue
            approval_id = approval.get("id")
            if not nonempty_string(approval_id):
                errors.append(f"{label}.id must be a non-empty string")
                continue
            if approval_id in approvals:
                errors.append(f"{label}.id must be unique")
            approvals[approval_id] = approval
            if approval.get("action") not in CONSEQUENTIAL_ACTIONS:
                errors.append(f"{label}.action must be action-specific and consequential")
            if not nonempty_string(approval.get("target")):
                errors.append(f"{label}.target must be a non-empty string")
            if not nonempty_string(approval.get("scope")):
                errors.append(f"{label}.scope must be a non-empty string")
            if not parse_timestamp(approval.get("approved_at")):
                errors.append(f"{label}.approved_at must be an ISO-8601 timestamp")

    steps = record.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("steps must be a non-empty list")
        steps = []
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
        for field in ("responsibility", "completion_condition"):
            if not nonempty_string(step.get(field)):
                errors.append(f"{label}.{field} must be a non-empty string")
        if not isinstance(step.get("required"), bool):
            errors.append(f"{label}.required must be boolean")
        for field in ("input_refs", "expected_outputs"):
            if not isinstance(step.get(field), list):
                errors.append(f"{label}.{field} must be a list")
        if isinstance(step.get("expected_outputs"), list) and not step["expected_outputs"]:
            errors.append(f"{label}.expected_outputs must not be empty")
        validate_refs(
            step.get("input_refs"),
            record_dir,
            f"{label}.input_refs",
            errors,
        )
        failure_policy = step.get("failure_policy")
        if failure_policy not in {"stop", "skip"}:
            errors.append(f"{label}.failure_policy must be stop or skip")
        if step.get("required") is True and failure_policy != "stop":
            errors.append(f"{label} required step failure_policy must be stop")
        condition = step.get("condition")
        if condition is not None:
            if not isinstance(condition, dict):
                errors.append(f"{label}.condition must be an object or null")
            else:
                if not nonempty_string(condition.get("description")):
                    errors.append(f"{label}.condition.description must be non-empty")
                if not isinstance(condition.get("decision"), bool):
                    errors.append(f"{label}.condition.decision must be boolean")
                validate_refs(
                    condition.get("evidence_refs"),
                    record_dir,
                    f"{label}.condition.evidence_refs",
                    errors,
                    require_nonempty=True,
                )
        step_status = step.get("status")
        if step_status not in STEP_STATES:
            errors.append(f"{label}.status is invalid")
        validate_history(
            step.get("status_history"),
            step_status,
            STEP_STATES,
            STEP_TRANSITIONS,
            label,
            errors,
        )
        validate_skill_identity(step.get("skill"), f"{label}.skill", errors)
        validate_refs(
            step.get("output_refs"),
            record_dir,
            f"{label}.output_refs",
            errors,
            require_nonempty=step_status == "completed",
        )
        verification = step.get("verification")
        if not isinstance(verification, dict):
            errors.append(f"{label}.verification must be an object")
        else:
            verify_status = verification.get("status")
            if verify_status not in VERIFY_STATES:
                errors.append(f"{label}.verification.status is invalid")
            validate_refs(
                verification.get("evidence_refs"),
                record_dir,
                f"{label}.verification.evidence_refs",
                errors,
                require_nonempty=verify_status == "passed",
            )
            if step_status == "completed" and verify_status != "passed":
                errors.append(f"{label} completed without passed verification")
        if step_status == "skipped":
            if step.get("required") is True:
                errors.append(f"{label} required step cannot be skipped")
            if not nonempty_string(step.get("skip_reason")):
                errors.append(f"{label}.skip_reason is required when skipped")
            if isinstance(condition, dict) and condition.get("decision") is True:
                errors.append(f"{label} cannot be skipped when condition decision is true")
        if isinstance(condition, dict) and condition.get("decision") is False:
            if step.get("required") is True:
                errors.append(f"{label} required step condition cannot decide false")
            if step_status != "skipped":
                errors.append(f"{label} must be skipped when condition decision is false")
        if step_status in {"blocked", "failed"} and not nonempty_string(
            step.get("failure_reason")
        ):
            errors.append(f"{label}.failure_reason is required when blocked or failed")
        validate_approval_links(step, approvals, label, errors)

    final_verification = record.get("final_verification")
    if not isinstance(final_verification, dict):
        errors.append("final_verification must be an object")
        final_status = None
    else:
        final_status = final_verification.get("status")
        if final_status not in VERIFY_STATES:
            errors.append("final_verification.status is invalid")
        validate_refs(
            final_verification.get("evidence_refs"),
            record_dir,
            "final_verification.evidence_refs",
            errors,
            require_nonempty=final_status == "passed",
        )

    if status == "completed":
        for index, step in enumerate(steps):
            if isinstance(step, dict):
                allowed = {"completed"} if step.get("required") is True else {
                    "completed",
                    "skipped",
                }
                if step.get("status") not in allowed:
                    errors.append(
                        f"completed run contains unfinished step steps[{index}]"
                    )
        if final_status != "passed":
            errors.append("completed run requires passed final_verification")

    return {
        "valid": not errors,
        "version": record.get("version"),
        "run_id": record.get("run_id"),
        "status": status,
        "errors": errors,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    try:
        record = json.loads(args.record.read_text(encoding="utf-8-sig"))
        result = validate_record(record, args.record.resolve())
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        result = {"valid": False, "errors": [str(exc)]}
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2 if args.pretty else None,
            sort_keys=args.pretty,
        )
    )
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
