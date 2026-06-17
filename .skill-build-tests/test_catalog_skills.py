import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).parents[1]
    / ".skill-build"
    / "recommend-skill-workflows"
    / "scripts"
    / "catalog_skills.py"
)
TEST_TEMP_ROOT = Path(__file__).parent / "fixtures"
TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
SPEC = importlib.util.spec_from_file_location("catalog_skills", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def write_skill(path: Path, name: str, description: str, body: str = "# Body") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )


class CatalogSkillsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = TEST_TEMP_ROOT / self._testMethodName
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True, exist_ok=True)
        self.skills = self.root / "skills"
        self.plugins = self.root / "plugins" / "cache"

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def scan(self):
        return MODULE.scan_catalog(self.skills, self.plugins)

    def test_local_entries_exclude_system_and_self(self):
        write_skill(self.skills / "writer" / "SKILL.md", "writer", "Write useful content")
        write_skill(
            self.skills / ".system" / "internal" / "SKILL.md",
            "internal",
            "Internal helper",
        )
        write_skill(
            self.skills / "recommend-skill-workflows" / "SKILL.md",
            "recommend-skill-workflows",
            "Self",
        )

        result = self.scan()

        self.assertEqual([item["source_id"] for item in result["skills"]], ["local:writer"])
        self.assertEqual(
            result["scan"]["excluded"],
            {"system": 1, "self": 1, "alias": 0},
        )

    def test_plugin_source_id_ignores_version_and_keeps_nested_folder(self):
        write_skill(
            self.plugins
            / "openai-curated-remote"
            / "data-analytics"
            / "0.1.38-version"
            / "skills"
            / "build-report"
            / "report-to-pdf"
            / "SKILL.md",
            "report-to-pdf",
            "Make PDF reports",
        )

        result = self.scan()

        self.assertEqual(
            result["skills"][0]["source_id"],
            "plugin:openai-curated-remote/data-analytics/build-report/report-to-pdf",
        )
        self.assertEqual(result["skills"][0]["source_type"], "plugin")

    def test_plugin_system_skill_is_excluded(self):
        write_skill(
            self.plugins
            / "openai-curated"
            / "internal"
            / "version"
            / "skills"
            / ".system"
            / "helper"
            / "SKILL.md",
            "helper",
            "Internal plugin helper",
        )

        result = self.scan()

        self.assertEqual(result["skills"], [])
        self.assertEqual(result["scan"]["excluded"]["system"], 1)

    def test_invalid_frontmatter_is_reported_and_excluded(self):
        broken = self.skills / "broken" / "SKILL.md"
        broken.parent.mkdir(parents=True)
        broken.write_text("---\nname: [broken\n---\n", encoding="utf-8")

        result = self.scan()

        self.assertEqual(result["skills"], [])
        self.assertEqual(len(result["issues"]), 1)
        self.assertIn("broken", result["issues"][0]["skill_md_path"])

    def test_duplicate_names_are_retained_and_marked(self):
        write_skill(self.skills / "writer" / "SKILL.md", "writer", "Local writer")
        write_skill(
            self.plugins
            / "openai-curated"
            / "content"
            / "version"
            / "skills"
            / "writer"
            / "SKILL.md",
            "writer",
            "Plugin writer",
        )

        result = self.scan()

        self.assertEqual(len(result["skills"]), 2)
        for entry in result["skills"]:
            self.assertIn("duplicate_name:writer", entry["issues"])
            self.assertIn("normalized_name_conflict:writer", entry["issues"])

    def test_body_is_not_parsed_as_frontmatter(self):
        write_skill(
            self.skills / "safe" / "SKILL.md",
            "safe",
            "Valid metadata",
            body="---\n: invalid body yaml [\n---",
        )

        result = self.scan()

        self.assertEqual(result["skills"][0]["name"], "safe")
        self.assertEqual(result["issues"], [])

    def test_entry_includes_identity_fingerprint_and_source_channel(self):
        skill_md = self.skills / "writer" / "SKILL.md"
        write_skill(skill_md, "writer", "Write useful content")

        result = self.scan()
        entry = result["skills"][0]

        self.assertEqual(entry["source_channel"], "local")
        self.assertEqual(len(entry["skill_md_sha256"]), 64)
        self.assertEqual(entry["skill_md_path"], str(skill_md.resolve()))

    def test_normalized_name_and_source_conflicts_are_reported(self):
        write_skill(self.skills / "writer" / "SKILL.md", "writer", "First")
        write_skill(self.skills / "Ｗriter" / "SKILL.md", "Ｗriter", "Second")

        result = self.scan()

        self.assertEqual(len(result["skills"]), 2)
        for entry in result["skills"]:
            self.assertIn("normalized_name_conflict:writer", entry["issues"])
            self.assertIn(
                "normalized_source_id_conflict:local:writer",
                entry["issues"],
            )

    def test_resolved_path_outside_root_is_rejected(self):
        outside = self.root / "outside" / "SKILL.md"
        write_skill(outside, "outside", "Outside root")

        with self.assertRaisesRegex(ValueError, "escapes configured root"):
            MODULE.require_within_root(outside, self.skills.resolve())

    def test_cli_forces_utf8_output_in_legacy_console_encoding(self):
        write_skill(self.skills / "中文" / "SKILL.md", "中文", "中文描述")
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "cp1252"

        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--skills-root",
                str(self.skills),
                "--plugins-root",
                str(self.plugins),
            ],
            capture_output=True,
            env=env,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr.decode(errors="replace"))
        output = json.loads(completed.stdout.decode("utf-8"))
        self.assertEqual(output["skills"][0]["name"], "中文")


if __name__ == "__main__":
    unittest.main()
