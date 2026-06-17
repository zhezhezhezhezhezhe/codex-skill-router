#!/usr/bin/env python3
"""Audit a saved route recipe against the current Skill catalog."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from catalog_skills import default_codex_home, scan_catalog
from workflow_v1 import load_json, utc_now, validate_route_recipe


TRUST_RANK = {"unknown": 0, "local": 1, "curated": 2}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def audit_recipe(recipe: dict, catalog: dict) -> dict:
    errors = validate_route_recipe(recipe)
    if errors:
        return {"status": "block", "audited_at": utc_now(), "findings": [{"severity": "block", "code": "invalid_recipe", "detail": item} for item in errors]}
    if recipe.get("status") == "retired":
        return {
            "status": "block",
            "audited_at": utc_now(),
            "route_id": recipe.get("route_id"),
            "revision": recipe.get("revision"),
            "findings": [
                {
                    "severity": "block",
                    "code": "route_retired",
                    "detail": recipe.get("retired_reason", "route is retired"),
                }
            ],
        }
    by_source: dict[str, list[dict]] = {}
    for entry in catalog["skills"]:
        by_source.setdefault(entry["source_id"], []).append(entry)
    findings = []
    for index, step in enumerate(recipe["steps"]):
        baseline = step["skill"]
        source_id = baseline["source_id"]
        matches = by_source.get(source_id, [])
        label = f"steps[{index}]"
        if not matches:
            findings.append({"severity": "block", "code": "source_missing", "step": label, "source_id": source_id})
            continue
        if len(matches) != 1:
            findings.append({"severity": "block", "code": "source_ambiguous", "step": label, "source_id": source_id})
            continue
        current = matches[0]
        if any(issue.startswith(("duplicate_source_id:", "normalized_source_id_conflict:")) for issue in current.get("issues", [])):
            findings.append({"severity": "block", "code": "source_ambiguous", "step": label, "source_id": source_id})
        if current["source_type"] != baseline["source_type"] or current["source_channel"] != baseline["source_channel"]:
            findings.append({"severity": "block", "code": "source_identity_changed", "step": label, "source_id": source_id})
        current_trust = current["trust_tier"]
        baseline_trust = baseline["trust_tier"]
        if TRUST_RANK[current_trust] < TRUST_RANK[baseline_trust]:
            findings.append({"severity": "block", "code": "trust_downgrade", "step": label, "source_id": source_id, "from": baseline_trust, "to": current_trust})
        elif current_trust != baseline_trust or current_trust == "unknown":
            findings.append({"severity": "review", "code": "trust_review", "step": label, "source_id": source_id, "from": baseline_trust, "to": current_trust})
        if current["name"] != baseline["name"]:
            findings.append({"severity": "review", "code": "name_changed", "step": label, "source_id": source_id, "from": baseline["name"], "to": current["name"]})
        if current["skill_md_sha256"] != baseline["skill_md_sha256"]:
            findings.append({"severity": "review", "code": "skill_content_changed", "step": label, "source_id": source_id})
        for resource in baseline.get("required_resources", []):
            resource_path = Path(resource["path"])
            if not resource_path.exists():
                findings.append({"severity": "block", "code": "resource_missing", "step": label, "path": resource["path"]})
            elif sha256_file(resource_path) != resource["sha256"].upper():
                findings.append({"severity": "review", "code": "resource_changed", "step": label, "path": resource["path"]})
    status = "block" if any(item["severity"] == "block" for item in findings) else "review" if findings else "pass"
    return {"status": status, "audited_at": utc_now(), "route_id": recipe["route_id"], "revision": recipe.get("revision"), "findings": findings}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=Path)
    codex_home = default_codex_home()
    parser.add_argument("--skills-root", type=Path, default=codex_home / "skills")
    parser.add_argument("--plugins-root", type=Path, default=codex_home / "plugins" / "cache")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    result = audit_recipe(load_json(args.recipe), scan_catalog(args.skills_root, args.plugins_root))
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None))
    return 1 if result["status"] == "block" else 0


if __name__ == "__main__":
    raise SystemExit(main())
