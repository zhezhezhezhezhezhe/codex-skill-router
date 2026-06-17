import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).parents[1]
    / ".skill-build"
    / "recommend-skill-workflows"
    / "scripts"
    / "validate_route_run.py"
)
TEST_TEMP_ROOT = Path(__file__).parent / "fixtures-route-run"
SPEC = importlib.util.spec_from_file_location("validate_route_run", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


class ValidateRouteRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = TEST_TEMP_ROOT / self._testMethodName
        self.root.mkdir(parents=True, exist_ok=True)
        self.skill_md = self.root / "skill" / "SKILL.md"
        self.skill_md.parent.mkdir(parents=True, exist_ok=True)
        self.skill_md.write_text(
            "---\nname: test-skill\ndescription: Test route runs\n---\n",
            encoding="utf-8",
        )
        (self.root / "step-output.md").write_text("step output", encoding="utf-8")
        (self.root / "step-proof.txt").write_text("step verified", encoding="utf-8")
        (self.root / "final-proof.txt").write_text("goal verified", encoding="utf-8")
        self.record_path = self.root / "route-run.json"

    def valid_record(self, goal: str = "Review a Skill") -> dict:
        return {
            "version": "0.1",
            "run_id": "rr-20260610T120000Z-abcdef12",
            "goal": goal,
            "created_at": "2026-06-10T12:00:00Z",
            "status": "completed",
            "status_history": [
                {"status": "pending", "at": "2026-06-10T12:00:00Z"},
                {"status": "running", "at": "2026-06-10T12:01:00Z"},
                {"status": "completed", "at": "2026-06-10T12:02:00Z"},
            ],
            "recording_consent": {
                "confirmed": True,
                "confirmed_at": "2026-06-10T11:59:00Z",
                "scope": "route_run_record",
            },
            "approvals": [],
            "steps": [
                {
                    "id": "step-1",
                    "required": True,
                    "skill": {
                        "name": "test-skill",
                        "source_id": "local:test-skill",
                        "source_type": "local",
                        "source_channel": "local",
                        "trust_tier": "local",
                        "skill_md_path": str(self.skill_md.resolve()),
                        "skill_md_sha256": sha256_file(self.skill_md),
                        "catalog_issues": [],
                        "used_resources": [],
                    },
                    "responsibility": "Review the target",
                    "input_refs": [],
                    "expected_outputs": ["A review"],
                    "completion_condition": "Review is complete",
                    "failure_policy": "stop",
                    "condition": None,
                    "status": "completed",
                    "status_history": [
                        {"status": "pending", "at": "2026-06-10T12:00:00Z"},
                        {"status": "running", "at": "2026-06-10T12:01:00Z"},
                        {"status": "completed", "at": "2026-06-10T12:02:00Z"},
                    ],
                    "output_refs": ["step-output.md"],
                    "verification": {
                        "status": "passed",
                        "evidence_refs": ["step-proof.txt"],
                    },
                    "consequential_actions": [],
                }
            ],
            "final_verification": {
                "status": "passed",
                "evidence_refs": ["final-proof.txt"],
            },
        }

    def validate(self, record: dict) -> dict:
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        return MODULE.validate_record(record, self.record_path.resolve())

    def test_valid_completed_record_passes(self):
        result = self.validate(self.valid_record())
        self.assertTrue(result["valid"], result["errors"])

    def test_recording_requires_separate_consent(self):
        record = self.valid_record()
        record["recording_consent"]["confirmed"] = False
        result = self.validate(record)
        self.assertIn("recording_consent.confirmed must be true", result["errors"])

    def test_required_step_cannot_be_skipped(self):
        record = self.valid_record()
        step = record["steps"][0]
        step["status"] = "skipped"
        step["status_history"] = [
            {"status": "pending", "at": "2026-06-10T12:00:00Z"},
            {"status": "skipped", "at": "2026-06-10T12:01:00Z"},
        ]
        step["skip_reason"] = "Not needed"
        result = self.validate(record)
        self.assertIn("steps[0] required step cannot be skipped", result["errors"])

    def test_optional_skip_requires_reason(self):
        record = self.valid_record()
        step = record["steps"][0]
        step["required"] = False
        step["status"] = "skipped"
        step["status_history"] = [
            {"status": "pending", "at": "2026-06-10T12:00:00Z"},
            {"status": "skipped", "at": "2026-06-10T12:01:00Z"},
        ]
        step["output_refs"] = []
        step["verification"] = {"status": "not_required", "evidence_refs": []}
        result = self.validate(record)
        self.assertIn("steps[0].skip_reason is required when skipped", result["errors"])

    def test_condition_false_requires_optional_skipped_step_and_evidence(self):
        record = self.valid_record()
        (self.root / "condition-proof.txt").write_text("not needed", encoding="utf-8")
        step = record["steps"][0]
        step["required"] = False
        step["failure_policy"] = "skip"
        step["condition"] = {
            "description": "Only run when review is requested",
            "decision": False,
            "evidence_refs": ["condition-proof.txt"],
        }
        step["status"] = "skipped"
        step["status_history"] = [
            {"status": "pending", "at": "2026-06-10T12:00:00Z"},
            {"status": "skipped", "at": "2026-06-10T12:01:00Z"},
        ]
        step["skip_reason"] = "Condition evaluated false"
        step["output_refs"] = []
        step["verification"] = {"status": "not_required", "evidence_refs": []}
        result = self.validate(record)
        self.assertTrue(result["valid"], result["errors"])

    def test_required_step_failure_policy_must_stop(self):
        record = self.valid_record()
        record["steps"][0]["failure_policy"] = "skip"
        result = self.validate(record)
        self.assertIn(
            "steps[0] required step failure_policy must be stop",
            result["errors"],
        )

    def test_completed_step_requires_output_and_verification_evidence(self):
        record = self.valid_record()
        record["steps"][0]["output_refs"] = []
        record["steps"][0]["verification"] = {
            "status": "passed",
            "evidence_refs": [],
        }
        result = self.validate(record)
        self.assertFalse(result["valid"])
        self.assertIn(
            "steps[0].output_refs must contain at least one evidence reference",
            result["errors"],
        )

    def test_illegal_status_transition_is_rejected(self):
        record = self.valid_record()
        record["steps"][0]["status_history"] = [
            {"status": "pending", "at": "2026-06-10T12:00:00Z"},
            {"status": "completed", "at": "2026-06-10T12:02:00Z"},
        ]
        result = self.validate(record)
        self.assertIn(
            "steps[0] has illegal status transition pending->completed",
            result["errors"],
        )

    def test_status_history_timestamps_must_be_chronological(self):
        record = self.valid_record()
        record["steps"][0]["status_history"][1]["at"] = "2026-06-10T12:03:00Z"
        result = self.validate(record)
        self.assertIn(
            "steps[0].status_history timestamps must be chronological",
            result["errors"],
        )

    def test_consequential_action_requires_matching_separate_approval(self):
        record = self.valid_record()
        record["steps"][0]["consequential_actions"] = [
            {
                "action": "external_write",
                "target": "customer-site",
                "approval_id": "approval-1",
            }
        ]
        result = self.validate(record)
        self.assertIn(
            "steps[0].consequential_actions[0] requires a separate matching approval",
            result["errors"],
        )

    def test_route_execution_approval_does_not_authorize_external_action(self):
        record = self.valid_record()
        record["approvals"] = [
            {
                "id": "approval-1",
                "action": "route_execution",
                "target": "customer-site",
                "approved_at": "2026-06-10T11:59:00Z",
                "scope": "write the reviewed page to customer-site",
            }
        ]
        record["steps"][0]["consequential_actions"] = [
            {
                "action": "external_write",
                "target": "customer-site",
                "approval_id": "approval-1",
            }
        ]
        result = self.validate(record)
        self.assertFalse(result["valid"])
        self.assertTrue(
            any("action must be action-specific" in error for error in result["errors"])
        )

    def test_matching_action_specific_approval_passes(self):
        record = self.valid_record()
        record["approvals"] = [
            {
                "id": "approval-1",
                "action": "external_write",
                "target": "customer-site",
                "approved_at": "2026-06-10T11:59:00Z",
                "scope": "write the reviewed page to customer-site",
            }
        ]
        record["steps"][0]["consequential_actions"] = [
            {
                "action": "external_write",
                "target": "customer-site",
                "approval_id": "approval-1",
            }
        ]
        result = self.validate(record)
        self.assertTrue(result["valid"], result["errors"])

    def test_skill_fingerprint_mismatch_is_rejected(self):
        record = self.valid_record()
        record["steps"][0]["skill"]["skill_md_sha256"] = "0" * 64
        result = self.validate(record)
        self.assertTrue(
            any("skill_md_sha256 does not match" in error for error in result["errors"])
        )

    def test_run_id_format_is_enforced(self):
        record = self.valid_record()
        record["run_id"] = "friendly-name"
        result = self.validate(record)
        self.assertTrue(any("run_id must match" in error for error in result["errors"]))

    def test_ambiguous_source_id_conflict_is_rejected(self):
        record = self.valid_record()
        record["steps"][0]["skill"]["catalog_issues"] = [
            "normalized_source_id_conflict:local:test-skill"
        ]
        result = self.validate(record)
        self.assertTrue(
            any("ambiguous source_id conflict" in error for error in result["errors"])
        )

    def test_secret_fields_are_rejected(self):
        record = self.valid_record()
        record["token"] = "do-not-store-this"
        result = self.validate(record)
        self.assertIn("record.token is not allowed in a route run record", result["errors"])

    def test_completed_run_cannot_contain_blocked_step(self):
        record = self.valid_record()
        step = record["steps"][0]
        step["status"] = "blocked"
        step["status_history"] = [
            {"status": "pending", "at": "2026-06-10T12:00:00Z"},
            {"status": "blocked", "at": "2026-06-10T12:01:00Z"},
        ]
        step["failure_reason"] = "Missing permission"
        result = self.validate(record)
        self.assertIn("completed run contains unfinished step steps[0]", result["errors"])

    def test_three_domains_validate_repeatably_three_times(self):
        for domain in ("adoption-review", "content-production", "product-analysis"):
            for run in range(3):
                record = self.valid_record(goal=f"{domain}-{run}")
                suffix = hashlib.sha256(f"{domain}-{run}".encode()).hexdigest()[:8]
                record["run_id"] = f"rr-20260610T12000{run}Z-{suffix}"
                result = self.validate(copy.deepcopy(record))
                self.assertTrue(result["valid"], result["errors"])

    def test_declared_transition_matrices_are_enforced(self):
        timestamp = "2026-06-10T12:00:00Z"
        for transitions, states, label in (
            (MODULE.RUN_TRANSITIONS, MODULE.RUN_STATES, "run"),
            (MODULE.STEP_TRANSITIONS, MODULE.STEP_STATES, "step"),
        ):
            for previous in states:
                for following in states:
                    errors = []
                    MODULE.validate_history(
                        [
                            {"status": previous, "at": timestamp},
                            {"status": following, "at": timestamp},
                        ],
                        following,
                        states,
                        transitions,
                        label,
                        errors,
                    )
                    expected_allowed = following in transitions.get(previous, set())
                    has_transition_error = any(
                        "illegal status transition" in error for error in errors
                    )
                    self.assertEqual(
                        has_transition_error,
                        not expected_allowed,
                        f"{label} {previous}->{following}",
                    )

    def test_cli_returns_nonzero_and_json_for_invalid_record(self):
        record = self.valid_record()
        record["recording_consent"]["confirmed"] = False
        self.record_path.write_text(json.dumps(record), encoding="utf-8")

        completed = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.record_path)],
            capture_output=True,
            check=False,
        )

        self.assertEqual(completed.returncode, 1)
        output = json.loads(completed.stdout.decode("utf-8"))
        self.assertFalse(output["valid"])


if __name__ == "__main__":
    unittest.main()
