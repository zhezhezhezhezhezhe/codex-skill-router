# Codex Skill Router

`codex-skill-router` publishes the Codex Skill stored at `.skill-build/recommend-skill-workflows`. The installed Skill keeps its internal name, `recommend-skill-workflows`, and its user-visible name, **Skill 搭配顾问**.

It helps Codex recommend one focused route of complementary Skills before work begins, arrange the execution order, and identify missing inputs, permissions, tools, or decisions.

## When To Use

Use it when you want to:

- choose a Skill route for a product, content, data, research, or review task;
- plan execution order before Codex starts doing the work;
- precheck a pasted route card before reuse;
- review gaps before approving any install, permission, external write, or route-library action;
- create process evidence after explicit consent.

Do not use it for:

- ordinary one-step tasks, such as rewriting copy or explaining code;
- unattended, scheduled, retried, or durable workflow automation;
- proving the final result is semantically correct.

## Install

Copy the Skill directory into your local Codex skills directory:

```powershell
Copy-Item -Recurse -Force `
  .\.skill-build\recommend-skill-workflows `
  "$env:USERPROFILE\.codex\skills\recommend-skill-workflows"
```

Then ask Codex for a route, for example:

```text
我要做一份产品竞品分析，先别直接写报告，帮我搭配 Skill 并安排执行顺序。
```

## Validate

Run the unit and contract tests:

```powershell
py -3 -m unittest discover -s .skill-build-tests -p test_*.py
```

Run the deterministic v1 acceptance flow:

```powershell
py -3 .skill-build-tests\run_full_v1_acceptance.py
```

Run the Codex Skill validator:

```powershell
py -3 -X utf8 "$env:USERPROFILE\.codex\skills\skill-creator\scripts\quick_validate.py" .skill-build\recommend-skill-workflows
```

See [docs/validation-summary.md](docs/validation-summary.md) for the public v1 verification summary.

## v1 Boundaries

- It recommends routes by default; it does not execute them automatically.
- It separates route approval from verifiable run-record consent.
- A Route Run Record is inspectable process evidence, not proof that the result is correct.
- The route library is local, single-user, and never auto-loaded, auto-saved, or auto-executed.
- Installations, permissions, deletions, publishing, external writes, and gap resolution require separate approval.

## License

MIT. See [LICENSE](LICENSE).
