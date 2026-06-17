"""Generate repeatable raw acceptance evidence for Trusted Route Run Record v0.1."""

from __future__ import annotations

import importlib.util
import hashlib
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
BUILD = ROOT / ".skill-build" / "recommend-skill-workflows"
CATALOG_SCRIPT = BUILD / "scripts" / "catalog_skills.py"
VALIDATOR_SCRIPT = BUILD / "scripts" / "validate_route_run.py"
OUTPUT_ROOT = (
    ROOT
    / "recommend-skill-workflows-workspace"
    / "trusted-route-run-v0.1-acceptance"
    / "raw-runs"
)
CASES = {
    "adoption-review": "local:review-skill-adoption",
    "content-production": "local:khazix-writer",
    "product-analysis": "local:agency-product-manager",
}
TIMES = {
    "created": "2026-06-10T20:00:00Z",
    "running": "2026-06-10T20:01:00Z",
    "completed": "2026-06-10T20:02:00Z",
    "consent": "2026-06-10T19:59:00Z",
}


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


CATALOG = load_module("catalog_skills_acceptance", CATALOG_SCRIPT)


def build_record(domain: str, run_number: int, entry: dict, run_dir: Path) -> dict:
    evidence = run_dir / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "input.txt").write_text(
        f"Goal: complete a representative {domain} task.\n",
        encoding="utf-8",
    )
    (evidence / "step-output.txt").write_text(
        f"Representative {domain} output summary for run {run_number}.\n",
        encoding="utf-8",
    )
    (evidence / "step-verification.txt").write_text(
        "The expected output summary exists and is reviewable.\n",
        encoding="utf-8",
    )
    (evidence / "final-verification.txt").write_text(
        "The representative goal and completion condition were verified.\n",
        encoding="utf-8",
    )
    suffix = hashlib.sha256(f"{domain}-{run_number}".encode()).hexdigest()[:8]
    return {
        "version": "0.1",
        "run_id": f"rr-20260610T20000{run_number}Z-{suffix}",
        "goal": f"Complete a representative {domain} task",
        "created_at": TIMES["created"],
        "status": "completed",
        "status_history": [
            {"status": "pending", "at": TIMES["created"]},
            {"status": "running", "at": TIMES["running"]},
            {"status": "completed", "at": TIMES["completed"]},
        ],
        "recording_consent": {
            "confirmed": True,
            "confirmed_at": TIMES["consent"],
            "scope": "route_run_record",
        },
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
                "responsibility": f"Complete the representative {domain} task",
                "input_refs": ["evidence/input.txt"],
                "expected_outputs": [f"A reviewable {domain} output summary"],
                "completion_condition": "The expected output exists and is verified",
                "failure_policy": "stop",
                "condition": None,
                "status": "completed",
                "status_history": [
                    {"status": "pending", "at": TIMES["created"]},
                    {"status": "running", "at": TIMES["running"]},
                    {"status": "completed", "at": TIMES["completed"]},
                ],
                "output_refs": ["evidence/step-output.txt"],
                "verification": {
                    "status": "passed",
                    "evidence_refs": ["evidence/step-verification.txt"],
                },
                "consequential_actions": [],
            }
        ],
        "final_verification": {
            "status": "passed",
            "evidence_refs": ["evidence/final-verification.txt"],
        },
    }


def main() -> int:
    catalog = CATALOG.scan_catalog(
        CATALOG.default_codex_home() / "skills",
        CATALOG.default_codex_home() / "plugins" / "cache",
    )
    by_source: dict[str, list[dict]] = {}
    for entry in catalog["skills"]:
        by_source.setdefault(entry["source_id"], []).append(entry)

    manifest = {
        "version": "0.1",
        "domains": {},
        "all_passed": True,
    }
    for domain, source_id in CASES.items():
        matches = by_source.get(source_id, [])
        if len(matches) != 1:
            raise RuntimeError(f"{source_id} resolved to {len(matches)} entries")
        entry = matches[0]
        domain_results = []
        for run_number in range(1, 4):
            run_dir = OUTPUT_ROOT / domain / f"run-{run_number}"
            run_dir.mkdir(parents=True, exist_ok=True)
            record_path = run_dir / "route-run.json"
            record = build_record(domain, run_number, entry, run_dir)
            record_path.write_text(
                json.dumps(record, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            command = [
                sys.executable,
                str(VALIDATOR_SCRIPT),
                str(record_path),
                "--pretty",
            ]
            completed = subprocess.run(command, capture_output=True, check=False)
            (run_dir / "validator-command.txt").write_text(
                subprocess.list2cmdline(command) + "\n",
                encoding="utf-8",
            )
            (run_dir / "validator-output.json").write_bytes(completed.stdout)
            (run_dir / "validator-stderr.txt").write_bytes(completed.stderr)
            (run_dir / "validator-exit-code.txt").write_text(
                f"{completed.returncode}\n",
                encoding="utf-8",
            )
            output = json.loads(completed.stdout.decode("utf-8"))
            passed = completed.returncode == 0 and output.get("valid") is True
            manifest["all_passed"] = manifest["all_passed"] and passed
            domain_results.append(
                {
                    "run": run_number,
                    "run_id": record["run_id"],
                    "source_id": source_id,
                    "passed": passed,
                    "status_history": record["status_history"],
                }
            )
        manifest["domains"][domain] = domain_results

    manifest_path = OUTPUT_ROOT.parent / "repeatability-manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
