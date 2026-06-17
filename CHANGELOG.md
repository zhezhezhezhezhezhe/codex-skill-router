# Changelog

## v1.0.0

Initial public release of `codex-skill-router`, which publishes the **Skill 搭配顾问** Codex Skill stored as `recommend-skill-workflows`.

### Added

- Focused route recommendation with the fixed sections `推荐路线`, `执行顺序`, `当前缺口`, and `建议下一步`.
- Confirmed-route execution protocol that separates route approval from verifiable recording consent.
- Route Card v0.1 for reusable Markdown route suggestions after real execution and retrospective.
- Route Run Record v0.1 for inspectable process evidence.
- Route Recipe v1.0 and a local single-user route library with validate, save, list, show, update, retire, and delete operations.
- Drift audit for saved routes with `pass`, `review`, and `block` outcomes.
- Gap Plan v1.0 for controlled gap resolution with per-action approvals.
- Post-release monitoring prompts, log template, and issue templates for trigger, route-quality, and boundary reports.

### Verified

- 41 unit and contract tests passed.
- 12/12 deterministic v1 acceptance cases passed.
- Codex Skill quick validation passed.
- Usage observation covered route recommendation, ordinary-task non-triggering, confirmed execution, route-card replay, and gap-plan approval boundaries.

### Known Monitoring Points

- Watch for route-intent prompts that do not mention Skill or route language and fail to trigger.
- Watch for ordinary task requests that incorrectly trigger route recommendation.
- Watch for recommendations that include too many Skills or unnecessary steps.
- Watch for users misunderstanding route records as result-correctness guarantees or persistent workflow state.
