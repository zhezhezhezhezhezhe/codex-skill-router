#!/usr/bin/env python3
"""Catalog Skill metadata without loading Skill bodies or executing Skill code."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

try:
    import yaml
except ModuleNotFoundError:  # pragma: no cover - exercised in dependency-light envs
    yaml = None


DEFAULT_SELF_NAME = "recommend-skill-workflows"
MAX_FRONTMATTER_BYTES = 65536
CURATED_PLUGIN_CHANNELS = {
    "openai-bundled",
    "openai-curated",
    "openai-curated-remote",
    "openai-primary-runtime",
}


def default_codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))


def normalized_identifier(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def require_within_root(path: Path, root: Path) -> Path:
    resolved = path.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("resolved path escapes configured root") from exc
    return resolved


def parse_basic_frontmatter(raw: str) -> dict[str, Any]:
    """Parse the scalar YAML subset used by Skill metadata when PyYAML is absent."""
    data: dict[str, Any] = {}
    lines = raw.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1].isspace() or ":" not in line:
            raise ValueError("invalid YAML frontmatter")

        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise ValueError("invalid YAML frontmatter")

        if value in {"|", ">"}:
            block_lines: list[str] = []
            while index < len(lines):
                continuation = lines[index]
                if continuation.strip() and not continuation[:1].isspace():
                    break
                block_lines.append(continuation[2:] if continuation.startswith("  ") else continuation.lstrip())
                index += 1
            parsed_value = "\n".join(block_lines).strip() if value == "|" else " ".join(
                item.strip() for item in block_lines if item.strip()
            )
        elif value.startswith(("[", "{")) and not value.endswith(("]", "}")):
            raise ValueError("invalid YAML frontmatter")
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            parsed_value = value[1:-1]
        else:
            parsed_value = value
        data[key] = parsed_value
    return data


def read_frontmatter(skill_md: Path) -> dict[str, Any]:
    """Read only the YAML frontmatter at the beginning of a SKILL.md file."""
    lines: list[str] = []
    bytes_read = 0

    with skill_md.open("r", encoding="utf-8-sig") as handle:
        first = handle.readline()
        bytes_read += len(first.encode("utf-8"))
        if first.strip() != "---":
            raise ValueError("missing YAML frontmatter")

        for line in handle:
            bytes_read += len(line.encode("utf-8"))
            if bytes_read > MAX_FRONTMATTER_BYTES:
                raise ValueError("frontmatter exceeds 64 KiB")
            if line.strip() == "---":
                break
            lines.append(line)
        else:
            raise ValueError("unterminated YAML frontmatter")

    raw = "".join(lines)
    data = yaml.safe_load(raw) if yaml is not None else parse_basic_frontmatter(raw)
    if not isinstance(data, dict):
        raise ValueError("frontmatter must be a mapping")
    return data


def parse_metadata(skill_md: Path) -> tuple[str, str]:
    frontmatter = read_frontmatter(skill_md)
    name = frontmatter.get("name")
    description = frontmatter.get("description")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("missing or invalid name")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("missing or invalid description")
    return name.strip(), description.strip()


def local_source_id(skill_md: Path, skills_root: Path) -> str:
    relative_folder = skill_md.parent.relative_to(skills_root).as_posix()
    return f"local:{relative_folder}"


def plugin_source_id(skill_md: Path, plugins_root: Path) -> str:
    relative_parts = skill_md.relative_to(plugins_root).parts
    lowered = [part.lower() for part in relative_parts]
    if len(relative_parts) < 5 or "skills" not in lowered:
        raise ValueError("unrecognized plugin Skill path")

    skills_index = lowered.index("skills")
    if skills_index < 2 or skills_index >= len(relative_parts) - 1:
        raise ValueError("unrecognized plugin Skill path")

    channel = relative_parts[0]
    plugin = relative_parts[1]
    skill_folder = "/".join(relative_parts[skills_index + 1 : -1])
    if not skill_folder:
        raise ValueError("missing plugin Skill folder")
    return f"plugin:{channel}/{plugin}/{skill_folder}"


def make_entry(
    skill_md: Path,
    source_id: str,
    source_type: str,
    source_channel: str,
) -> dict[str, Any]:
    name, description = parse_metadata(skill_md)
    trust_tier = (
        "local"
        if source_type == "local"
        else "curated"
        if source_channel in CURATED_PLUGIN_CHANNELS
        else "unknown"
    )
    return {
        "name": name,
        "description": description,
        "source_id": source_id,
        "source_type": source_type,
        "source_channel": source_channel,
        "trust_tier": trust_tier,
        "skill_md_path": str(skill_md),
        "skill_md_sha256": sha256_file(skill_md),
        "issues": [],
    }


def scan_catalog(
    skills_root: Path,
    plugins_root: Path,
    self_name: str = DEFAULT_SELF_NAME,
) -> dict[str, Any]:
    skills_root = skills_root.expanduser().resolve()
    plugins_root = plugins_root.expanduser().resolve()
    entries: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []
    excluded = {"system": 0, "self": 0, "alias": 0}
    seen_paths: set[Path] = set()

    if skills_root.exists():
        for skill_md in sorted(skills_root.rglob("SKILL.md")):
            try:
                skill_md = require_within_root(skill_md, skills_root)
                if skill_md in seen_paths:
                    excluded["alias"] += 1
                    continue
                seen_paths.add(skill_md)
                relative = skill_md.relative_to(skills_root)
                if relative.parts and relative.parts[0] == ".system":
                    excluded["system"] += 1
                    continue
                entry = make_entry(
                    skill_md,
                    local_source_id(skill_md, skills_root),
                    "local",
                    "local",
                )
                if entry["name"] == self_name:
                    excluded["self"] += 1
                    continue
                entries.append(entry)
            except (
                (OSError, UnicodeError, ValueError)
                + ((yaml.YAMLError,) if yaml is not None else ())
            ) as exc:
                issues.append({"skill_md_path": str(skill_md), "issue": str(exc)})

    if plugins_root.exists():
        for skill_md in sorted(plugins_root.rglob("SKILL.md")):
            try:
                skill_md = require_within_root(skill_md, plugins_root)
                if skill_md in seen_paths:
                    excluded["alias"] += 1
                    continue
                seen_paths.add(skill_md)
                relative = skill_md.relative_to(plugins_root)
                if ".system" in relative.parts:
                    excluded["system"] += 1
                    continue
                source_id = plugin_source_id(skill_md, plugins_root)
                source_channel = source_id.split(":", 1)[1].split("/", 1)[0]
                entry = make_entry(skill_md, source_id, "plugin", source_channel)
                if entry["name"] == self_name:
                    excluded["self"] += 1
                    continue
                entries.append(entry)
            except (
                (OSError, UnicodeError, ValueError)
                + ((yaml.YAMLError,) if yaml is not None else ())
            ) as exc:
                issues.append({"skill_md_path": str(skill_md), "issue": str(exc)})

    name_counts = Counter(entry["name"] for entry in entries)
    source_counts = Counter(entry["source_id"] for entry in entries)
    normalized_name_counts = Counter(
        normalized_identifier(entry["name"]) for entry in entries
    )
    normalized_source_counts = Counter(
        normalized_identifier(entry["source_id"]) for entry in entries
    )
    for entry in entries:
        if name_counts[entry["name"]] > 1:
            entry["issues"].append(f"duplicate_name:{entry['name']}")
        if source_counts[entry["source_id"]] > 1:
            entry["issues"].append(f"duplicate_source_id:{entry['source_id']}")
        normalized_name = normalized_identifier(entry["name"])
        if normalized_name_counts[normalized_name] > 1:
            entry["issues"].append(f"normalized_name_conflict:{normalized_name}")
        normalized_source = normalized_identifier(entry["source_id"])
        if normalized_source_counts[normalized_source] > 1:
            entry["issues"].append(f"normalized_source_id_conflict:{normalized_source}")

    entries.sort(key=lambda item: item["source_id"])
    issues.sort(key=lambda item: item["skill_md_path"])
    return {
        "skills": entries,
        "issues": issues,
        "scan": {
            "skills_root": str(skills_root),
            "plugins_root": str(plugins_root),
            "excluded": excluded,
            "conflicts": {
                "duplicate_names": sum(count > 1 for count in name_counts.values()),
                "duplicate_source_ids": sum(
                    count > 1 for count in source_counts.values()
                ),
                "normalized_names": sum(
                    count > 1 for count in normalized_name_counts.values()
                ),
                "normalized_source_ids": sum(
                    count > 1 for count in normalized_source_counts.values()
                ),
            },
        },
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    codex_home = default_codex_home()
    parser = argparse.ArgumentParser(
        description="Catalog Skill metadata without reading Skill bodies."
    )
    parser.add_argument("--skills-root", type=Path, default=codex_home / "skills")
    parser.add_argument("--plugins-root", type=Path, default=codex_home / "plugins" / "cache")
    parser.add_argument("--self-name", default=DEFAULT_SELF_NAME)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    catalog = scan_catalog(args.skills_root, args.plugins_root, args.self_name)
    print(
        json.dumps(
            catalog,
            ensure_ascii=False,
            indent=2 if args.pretty else None,
            sort_keys=args.pretty,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
