# v1 Monitoring Log Template

Use this template during the 7-day post-release monitoring window. Every observed issue should become a GitHub issue before any Skill behavior change is planned.

## Session Metadata

- Date:
- Tester:
- Environment:
- Installed Skill path:
- Skill version or commit:

## Observation Entry

Copy this block for each prompt.

```markdown
### Observation

- Date:
- Prompt:
- Scenario:
  - [ ] Should trigger
  - [ ] Should not trigger
  - [ ] Route quality
  - [ ] Execution/recording boundary
  - [ ] Route card replay
  - [ ] Gap resolution
- Expected behavior:
- Actual behavior:
- Result:
  - [ ] Pass
  - [ ] Watch
  - [ ] Fail
- Issue category:
  - [ ] False negative trigger
  - [ ] False positive trigger
  - [ ] Over-heavy route
  - [ ] Wrong route order
  - [ ] Missing or incorrect gap
  - [ ] Approval or recording boundary risk
  - [ ] User confusion about route records/cards/library
- Evidence link or transcript excerpt:
- GitHub issue:
- v1.0.1 needed:
  - [ ] No
  - [ ] Yes, if repeated
  - [ ] Yes, immediate boundary risk
```

## v1.0.1 Escalation Rule

Start a v1.0.1 fix plan when either condition is met:

- Any approval, recording, save, install, publish, delete, authorization, external-write, or result-correctness boundary risk occurs once.
- The same non-blocking issue type occurs at least twice during the monitoring window.

## Weekly Summary

```markdown
## Monitoring Summary

- Window:
- Total prompts tested:
- Pass:
- Watch:
- Fail:
- Issues opened:
- Repeated issue types:
- v1.0.1 recommendation:
  - [ ] No fix needed
  - [ ] Description-only fix
  - [ ] SKILL.md behavior wording fix
  - [ ] Test/acceptance evidence update
  - [ ] Block release reuse until fixed
```
