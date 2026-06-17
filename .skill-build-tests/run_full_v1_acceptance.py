"""Run the complete deterministic recommend-skill-workflows v1 lifecycle."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
BUILD = ROOT / ".skill-build" / "recommend-skill-workflows"
SCRIPTS = BUILD / "scripts"
ACCEPTANCE = ROOT / "recommend-skill-workflows-workspace" / "full-v1-acceptance"
RAW = ACCEPTANCE / "raw-integration"
SANDBOX = ACCEPTANCE / "sandbox"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_case(name: str, command: list[str], expected_code: int = 0) -> dict:
    case = RAW / name
    case.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(command, capture_output=True, check=False)
    (case / "command.txt").write_text(subprocess.list2cmdline(command) + "\n", encoding="utf-8")
    (case / "stdout.json").write_bytes(completed.stdout)
    (case / "stderr.txt").write_bytes(completed.stderr)
    (case / "exit-code.txt").write_text(f"{completed.returncode}\n", encoding="utf-8")
    passed = completed.returncode == expected_code
    return {"name": name, "passed": passed, "exit_code": completed.returncode, "expected_code": expected_code}


def main() -> int:
    shutil.rmtree(RAW, ignore_errors=True)
    shutil.rmtree(SANDBOX, ignore_errors=True)
    skills = SANDBOX / "codex" / "skills"
    plugins = SANDBOX / "codex" / "plugins" / "cache"
    library = SANDBOX / "route-library"
    skill_md = skills / "test-review" / "SKILL.md"
    skill_md.parent.mkdir(parents=True, exist_ok=True)
    skill_md.write_text("---\nname: test-review\ndescription: Review a proposal\n---\n", encoding="utf-8")
    evidence = SANDBOX / "run" / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    for name, content in {
        "input.txt": "proposal",
        "output.txt": "review",
        "proof.txt": "verified",
        "final.txt": "goal verified",
    }.items():
        (evidence / name).write_text(content, encoding="utf-8")

    cases = []
    catalog_path = SANDBOX / "catalog.json"
    catalog_command = [
        sys.executable,
        str(SCRIPTS / "catalog_skills.py"),
        "--skills-root",
        str(skills),
        "--plugins-root",
        str(plugins),
        "--pretty",
    ]
    completed = subprocess.run(catalog_command, capture_output=True, check=False)
    catalog_path.write_bytes(completed.stdout)
    cases.append(run_case("01-catalog", catalog_command))
    entry = json.loads(completed.stdout.decode("utf-8"))["skills"][0]

    run_record = {
        "version": "0.1",
        "run_id": "rr-20260610T220000Z-1234abcd",
        "goal": "Review a proposal",
        "created_at": "2026-06-10T22:00:00Z",
        "status": "completed",
        "status_history": [
            {"status": "pending", "at": "2026-06-10T22:00:00Z"},
            {"status": "running", "at": "2026-06-10T22:01:00Z"},
            {"status": "completed", "at": "2026-06-10T22:02:00Z"},
        ],
        "recording_consent": {"confirmed": True, "confirmed_at": "2026-06-10T21:59:00Z", "scope": "route_run_record"},
        "approvals": [],
        "steps": [
            {
                "id": "step-1",
                "required": True,
                "skill": {
                    "name": entry["name"],
                    "source_id": entry["source_id"],
                    "source_type": entry["source_type"],
                    "source_channel": entry["source_channel"],
                    "trust_tier": entry["trust_tier"],
                    "skill_md_path": entry["skill_md_path"],
                    "skill_md_sha256": entry["skill_md_sha256"],
                    "catalog_issues": entry["issues"],
                    "used_resources": [],
                },
                "responsibility": "Review the proposal",
                "input_refs": [str((evidence / "input.txt").resolve())],
                "expected_outputs": ["Review"],
                "completion_condition": "Review exists",
                "failure_policy": "stop",
                "condition": None,
                "status": "completed",
                "status_history": [
                    {"status": "pending", "at": "2026-06-10T22:00:00Z"},
                    {"status": "running", "at": "2026-06-10T22:01:00Z"},
                    {"status": "completed", "at": "2026-06-10T22:02:00Z"},
                ],
                "output_refs": [str((evidence / "output.txt").resolve())],
                "verification": {"status": "passed", "evidence_refs": [str((evidence / "proof.txt").resolve())]},
                "consequential_actions": [],
            }
        ],
        "final_verification": {"status": "passed", "evidence_refs": [str((evidence / "final.txt").resolve())]},
    }
    run_path = SANDBOX / "run" / "route-run.json"
    write_json(run_path, run_record)
    cases.append(run_case("02-validate-run", [sys.executable, str(SCRIPTS / "validate_route_run.py"), str(run_path), "--pretty"]))

    recipe = {
        "version": "1.0",
        "route_id": "route-test-review",
        "name": "Test review",
        "goal_pattern": "Review proposals",
        "applicable_when": "A proposal needs adoption review",
        "not_applicable_when": "The request is code review",
        "completion_condition": "Review exists",
        "created_from_run_id": run_record["run_id"],
        "reviewed": True,
        "reviewed_at": "2026-06-10T22:03:00Z",
        "retrospective_summary": "The review step was sufficient and verified.",
        "status": "active",
        "known_gaps": [],
        "known_limitations": ["Does not prove result correctness"],
        "tags": ["review"],
        "steps": [
            {
                "id": "step-1",
                "name": "Review",
                "required": True,
                "skill": {
                    "name": entry["name"],
                    "source_id": entry["source_id"],
                    "source_type": entry["source_type"],
                    "source_channel": entry["source_channel"],
                    "skill_md_sha256": entry["skill_md_sha256"],
                    "trust_tier": entry["trust_tier"],
                    "required_resources": [],
                },
                "responsibility": "Review the proposal",
                "input_contract": "Proposal text",
                "output_contract": "Review report",
                "completion_condition": "Review exists",
                "condition": None,
                "failure_policy": "stop",
            }
        ],
    }
    recipe_path = SANDBOX / "recipe.json"
    write_json(recipe_path, recipe)
    library_base = [sys.executable, str(SCRIPTS / "manage_route_library.py"), "--library-root", str(library), "--pretty"]
    cases.append(run_case("03-save-route", library_base + ["save", "--recipe", str(recipe_path), "--run-record", str(run_path)]))
    cases.append(run_case("04-list-routes", library_base + ["list"]))
    saved_recipe = library / "route-test-review" / "route.json"
    cases.append(run_case("05-audit-pass", [sys.executable, str(SCRIPTS / "audit_route_recipe.py"), str(saved_recipe), "--skills-root", str(skills), "--plugins-root", str(plugins), "--pretty"]))

    skill_md.write_text("---\nname: test-review\ndescription: Changed review behavior\n---\n", encoding="utf-8")
    cases.append(run_case("06-audit-review", [sys.executable, str(SCRIPTS / "audit_route_recipe.py"), str(saved_recipe), "--skills-root", str(skills), "--plugins-root", str(plugins), "--pretty"]))
    skill_md.unlink()
    cases.append(run_case("07-audit-block-missing", [sys.executable, str(SCRIPTS / "audit_route_recipe.py"), str(saved_recipe), "--skills-root", str(skills), "--plugins-root", str(plugins), "--pretty"], expected_code=1))

    result_ref = SANDBOX / "gap-result.txt"
    result_ref.write_text("tool installed after approval", encoding="utf-8")
    gap_plan = {
        "version": "1.0",
        "plan_id": "gap-test-tool",
        "goal": "Fill a required tool gap",
        "created_at": "2026-06-10T22:03:00Z",
        "gaps": [
            {
                "id": "gap-1",
                "type": "tool",
                "impact": "must",
                "description": "A tool is missing",
                "resolution": {
                    "action": "install_tool",
                    "target": "example-tool",
                    "scope": "install example-tool version 1",
                    "requires_approval": True,
                    "status": "proposed",
                    "result_refs": [],
                },
            }
        ],
    }
    gap_path = SANDBOX / "gap-plan.json"
    write_json(gap_path, gap_plan)
    gap_base = [sys.executable, str(SCRIPTS / "manage_gap_plan.py"), str(gap_path), "--pretty"]
    cases.append(run_case("08-gap-validate", gap_base + ["validate"]))
    cases.append(run_case("09-gap-approve", gap_base + ["approve", "--gap-id", "gap-1", "--scope", "install example-tool version 1"]))
    cases.append(run_case("10-gap-complete", gap_base + ["complete", "--gap-id", "gap-1", "--result-ref", str(result_ref)]))
    cases.append(run_case("11-route-retire", library_base + ["retire", "--route-id", "route-test-review", "--reason", "test complete"]))
    cases.append(run_case("12-route-delete", library_base + ["delete", "--route-id", "route-test-review", "--confirm-route-id", "route-test-review"]))

    manifest = {
        "version": "1.0",
        "all_passed": all(case["passed"] for case in cases),
        "global_external_write_performed": False,
        "cases": cases,
    }
    write_json(ACCEPTANCE / "integration-manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
