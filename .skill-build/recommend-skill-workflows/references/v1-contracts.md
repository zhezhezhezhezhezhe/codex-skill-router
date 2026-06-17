# Recommend Skill Workflows v1 Contracts

Read this reference only when creating a saved route recipe or a controlled gap plan.

## Route Recipe v1.0

```json
{
  "version": "1.0",
  "route_id": "route-lowercase-slug",
  "name": "User-facing route name",
  "goal_pattern": "Goals this route serves",
  "applicable_when": "When to use it",
  "not_applicable_when": "When not to use it",
  "completion_condition": "Observable final completion condition",
  "created_from_run_id": "rr-...",
  "reviewed": true,
  "reviewed_at": "ISO-8601",
  "retrospective_summary": "What the completed execution taught and changed",
  "status": "active",
  "known_gaps": [],
  "known_limitations": [],
  "tags": [],
  "steps": [
    {
      "id": "step-1",
      "name": "User-facing step name",
      "required": true,
      "skill": {
        "name": "skill-name",
        "source_id": "exact source_id",
        "source_type": "local|plugin",
        "source_channel": "local or plugin channel",
        "skill_md_sha256": "SHA-256",
        "trust_tier": "local|curated|unknown",
        "required_resources": [
          {"path": "absolute path", "sha256": "SHA-256"}
        ]
      },
      "responsibility": "What this step owns",
      "input_contract": "Required inputs and handoff",
      "output_contract": "Expected output and handoff",
      "completion_condition": "Observable step completion",
      "condition": null,
      "failure_policy": "stop"
    }
  ]
}
```

For an optional conditional step:

```json
{
  "required": false,
  "condition": {
    "description": "When this step should run",
    "default": "ask"
  },
  "failure_policy": "skip"
}
```

## Gap Plan v1.0

```json
{
  "version": "1.0",
  "plan_id": "gap-lowercase-slug",
  "goal": "Goal blocked or affected by gaps",
  "created_at": "ISO-8601",
  "gaps": [
    {
      "id": "gap-1",
      "type": "method|tool|permission|information|decision",
      "impact": "must|recommended|optional",
      "description": "What is missing",
      "resolution": {
        "action": "reuse_skill|create_skill|install_tool|request_authorization|request_information|request_decision",
        "target": "Exact target",
        "scope": "Exact proposed scope",
        "requires_approval": true,
        "status": "proposed",
        "result_refs": []
      }
    }
  ]
}
```

Every resolution begins as `proposed`. The user approves the exact action, target, and scope before it becomes `approved`. Only an approved action may become `completed` or `failed`; a completed action requires an existing result reference.
