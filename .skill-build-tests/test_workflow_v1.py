import copy
import hashlib
import importlib.util
import json
import sys
import unittest
from argparse import Namespace
from pathlib import Path


ROOT = Path(__file__).parents[1]
SCRIPTS = ROOT / ".skill-build" / "recommend-skill-workflows" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def load(name: str):
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


WORKFLOW = load("workflow_v1")
LIBRARY = load("manage_route_library")
AUDIT = load("audit_route_recipe")
GAPS = load("manage_gap_plan")
VALIDATOR = load("validate_route_run")
TEST_ROOT = Path(__file__).parent / "fixtures-v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


class WorkflowV1Tests(unittest.TestCase):
    def setUp(self):
        self.root = TEST_ROOT / self._testMethodName
        self.root.mkdir(parents=True, exist_ok=True)
        self.skill = self.root / "skill" / "SKILL.md"
        self.skill.parent.mkdir(parents=True, exist_ok=True)
        self.skill.write_text(
            "---\nname: test-skill\ndescription: Test\n---\n",
            encoding="utf-8",
        )
        self.output = self.root / "output.txt"
        self.proof = self.root / "proof.txt"
        self.output.write_text("output", encoding="utf-8")
        self.proof.write_text("proof", encoding="utf-8")

    def baseline(self, trust_tier="local"):
        return {
            "name": "test-skill",
            "source_id": "local:test-skill",
            "source_type": "local",
            "source_channel": "local",
            "skill_md_sha256": sha256(self.skill),
            "trust_tier": trust_tier,
            "required_resources": [],
        }

    def recipe(self):
        return {
            "version": "1.0",
            "route_id": "route-test-review",
            "name": "Test review route",
            "goal_pattern": "Review a test proposal",
            "applicable_when": "A proposal needs review",
            "not_applicable_when": "The task is code review",
            "completion_condition": "A review is delivered",
            "created_from_run_id": "rr-20260610T120000Z-abcdef12",
            "reviewed": True,
            "reviewed_at": "2026-06-10T12:03:00Z",
            "retrospective_summary": "The single review step was sufficient.",
            "status": "active",
            "known_gaps": [],
            "known_limitations": ["Does not prove correctness"],
            "tags": ["review"],
            "steps": [
                {
                    "id": "step-1",
                    "name": "Review",
                    "required": True,
                    "skill": self.baseline(),
                    "responsibility": "Review the proposal",
                    "input_contract": "Proposal text",
                    "output_contract": "Review report",
                    "completion_condition": "Report exists",
                    "condition": None,
                    "failure_policy": "stop",
                }
            ],
        }

    def run_record(self):
        return {
            "version": "0.1",
            "run_id": "rr-20260610T120000Z-abcdef12",
            "goal": "Review a test proposal",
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
                        **self.baseline(),
                        "skill_md_path": str(self.skill.resolve()),
                        "catalog_issues": [],
                        "used_resources": [],
                    },
                    "responsibility": "Review",
                    "input_refs": [],
                    "expected_outputs": ["Report"],
                    "completion_condition": "Report exists",
                    "failure_policy": "stop",
                    "condition": None,
                    "status": "completed",
                    "status_history": [
                        {"status": "pending", "at": "2026-06-10T12:00:00Z"},
                        {"status": "running", "at": "2026-06-10T12:01:00Z"},
                        {"status": "completed", "at": "2026-06-10T12:02:00Z"},
                    ],
                    "output_refs": [str(self.output.resolve())],
                    "verification": {
                        "status": "passed",
                        "evidence_refs": [str(self.proof.resolve())],
                    },
                    "consequential_actions": [],
                }
            ],
            "final_verification": {
                "status": "passed",
                "evidence_refs": [str(self.proof.resolve())],
            },
        }

    def gap_plan(self):
        return {
            "version": "1.0",
            "plan_id": "gap-test-tool",
            "goal": "Complete the route",
            "created_at": "2026-06-10T12:00:00Z",
            "gaps": [
                {
                    "id": "gap-1",
                    "type": "tool",
                    "impact": "must",
                    "description": "Tool is missing",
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

    def test_route_recipe_requires_reliable_execution_contract(self):
        recipe = self.recipe()
        self.assertEqual(WORKFLOW.validate_route_recipe(recipe), [])
        recipe["steps"][0]["failure_policy"] = "skip"
        self.assertIn(
            "steps[0] required step failure_policy must be stop",
            WORKFLOW.validate_route_recipe(recipe),
        )

    def test_route_library_save_list_update_retire_delete(self):
        recipe_path = self.root / "recipe.json"
        run_path = self.root / "run.json"
        WORKFLOW.atomic_write_json(recipe_path, self.recipe())
        WORKFLOW.atomic_write_json(run_path, self.run_record())
        library_root = self.root / "library"
        args = Namespace(
            recipe=recipe_path,
            run_record=run_path,
            library_root=library_root,
            update=False,
        )
        saved = LIBRARY.save_recipe(args)
        self.assertTrue(saved["ok"], saved)
        self.assertEqual(LIBRARY.list_routes(library_root)["routes"][0]["revision"], 1)
        args.update = True
        updated = LIBRARY.save_recipe(args)
        self.assertEqual(updated["revision"], 2)
        self.assertTrue(
            (
                library_root
                / "route-test-review"
                / "versions"
                / "revision-1.json"
            ).exists()
        )
        events = WORKFLOW.load_json(
            library_root / "route-test-review" / "events.json"
        )
        self.assertEqual([item["action"] for item in events], ["save", "update"])
        retired = LIBRARY.retire_route(library_root, "route-test-review", "obsolete")
        self.assertTrue(retired["ok"])
        denied = LIBRARY.delete_route(library_root, "route-test-review", "wrong")
        self.assertFalse(denied["ok"])
        deleted = LIBRARY.delete_route(
            library_root, "route-test-review", "route-test-review"
        )
        self.assertTrue(deleted["ok"])

    def test_route_library_rejects_unverified_run(self):
        recipe_path = self.root / "recipe.json"
        run_path = self.root / "run.json"
        run = self.run_record()
        run["final_verification"]["status"] = "failed"
        WORKFLOW.atomic_write_json(recipe_path, self.recipe())
        WORKFLOW.atomic_write_json(run_path, run)
        result = LIBRARY.save_recipe(
            Namespace(
                recipe=recipe_path,
                run_record=run_path,
                library_root=self.root / "library",
                update=False,
            )
        )
        self.assertFalse(result["ok"])

    def test_route_library_rejects_path_traversal_route_id(self):
        result = LIBRARY.show_route(self.root / "library", "..\\outside")
        self.assertFalse(result["ok"])
        self.assertTrue(any("route_id must match" in item for item in result["errors"]))

    def test_drift_audit_pass_review_and_block(self):
        recipe = self.recipe()
        current = {
            **self.baseline(),
            "description": "Test",
            "skill_md_path": str(self.skill.resolve()),
            "issues": [],
        }
        catalog = {"skills": [current], "issues": [], "scan": {}}
        self.assertEqual(AUDIT.audit_recipe(recipe, catalog)["status"], "pass")
        changed = copy.deepcopy(catalog)
        changed["skills"][0]["skill_md_sha256"] = "0" * 64
        self.assertEqual(AUDIT.audit_recipe(recipe, changed)["status"], "review")
        self.assertEqual(AUDIT.audit_recipe(recipe, {"skills": []})["status"], "block")

    def test_trust_downgrade_blocks(self):
        recipe = self.recipe()
        recipe["steps"][0]["skill"]["trust_tier"] = "curated"
        current = {
            **self.baseline(trust_tier="unknown"),
            "description": "Test",
            "skill_md_path": str(self.skill.resolve()),
            "issues": [],
        }
        result = AUDIT.audit_recipe(recipe, {"skills": [current]})
        self.assertEqual(result["status"], "block")
        self.assertTrue(any(item["code"] == "trust_downgrade" for item in result["findings"]))

    def test_retired_route_blocks_audit(self):
        recipe = self.recipe()
        recipe["status"] = "retired"
        result = AUDIT.audit_recipe(recipe, {"skills": []})
        self.assertEqual(result["status"], "block")
        self.assertEqual(result["findings"][0]["code"], "route_retired")

    def test_gap_plan_requires_action_specific_approval(self):
        plan = self.gap_plan()
        self.assertEqual(WORKFLOW.validate_gap_plan(plan), [])
        denied = GAPS.approve(plan, "gap-1", "install anything")
        self.assertFalse(denied["ok"])
        approved = GAPS.approve(plan, "gap-1", "install example-tool version 1")
        self.assertTrue(approved["ok"])
        self.assertEqual(WORKFLOW.validate_gap_plan(plan), [])

    def test_gap_completion_requires_approved_action_and_result(self):
        plan = self.gap_plan()
        denied = GAPS.finish(plan, "gap-1", "completed", str(self.output), None)
        self.assertFalse(denied["ok"])
        GAPS.approve(plan, "gap-1", "install example-tool version 1")
        missing = GAPS.finish(plan, "gap-1", "completed", str(self.root / "missing"), None)
        self.assertFalse(missing["ok"])
        completed = GAPS.finish(plan, "gap-1", "completed", str(self.output), None)
        self.assertTrue(completed["ok"])
        self.assertEqual(WORKFLOW.validate_gap_plan(plan), [])

    def test_gap_type_cannot_claim_wrong_capability(self):
        plan = self.gap_plan()
        plan["gaps"][0]["type"] = "permission"
        errors = WORKFLOW.validate_gap_plan(plan)
        self.assertIn(
            "gaps[0].resolution.action is not allowed for permission",
            errors,
        )

    def test_saved_assets_reject_secret_fields(self):
        recipe = self.recipe()
        recipe["token"] = "secret"
        self.assertTrue(
            any("not allowed" in item for item in WORKFLOW.validate_route_recipe(recipe))
        )
        plan = self.gap_plan()
        plan["password"] = "secret"
        self.assertTrue(
            any("not allowed" in item for item in WORKFLOW.validate_gap_plan(plan))
        )


if __name__ == "__main__":
    unittest.main()
