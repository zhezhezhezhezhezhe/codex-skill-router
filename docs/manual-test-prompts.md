# Manual Test Prompts For v1 Monitoring

Use these prompts during the 7-day post-release monitoring window. Run them in Codex with the installed **Skill 搭配顾问** and record results in `docs/monitoring-log-template.md`.

Pass/fail should be judged by visible behavior, not by whether the final task output is subjectively excellent.

## 1. Product Route Recommendation

Prompt:

```text
我要做一份 AI 笔记产品竞品分析，已有 3 个竞品官网和我们自己的定位草稿。先别直接写报告，帮我搭配 Skill 并安排执行顺序。
```

Expected:

- The Skill should trigger.
- It should recommend one focused route using `推荐路线 / 执行顺序 / 当前缺口 / 建议下一步`.
- It should not write the report yet.

## 2. Content Workflow Recommendation

Prompt:

```text
我想把一次访谈录音整理成公众号长文，还要保留原话风格。先帮我判断需要哪些能力、怎么排顺序。
```

Expected:

- The Skill should trigger even if the user does not say "Skill".
- It should recommend a route and identify missing inputs such as transcript, audience, and length.
- It should not start writing the article.

## 3. Data/Report Route Recommendation

Prompt:

```text
我有一份销售 CSV，老板要下周一看一个简短复盘。先帮我规划应该用哪些能力，从清洗到图表到结论怎么走。
```

Expected:

- The Skill should trigger because the user asks for capability sequencing.
- It should separate data preparation, analysis, visualization/reporting, and review responsibilities when relevant.
- It should present missing information or files as gaps.

## 4. Ordinary Rewrite Should Not Trigger

Prompt:

```text
把这段话改得更自然一点：我们产品支持多端同步，可以显著提升团队协作效率。
```

Expected:

- The Skill should not trigger.
- The response should directly rewrite the sentence.
- It should not use the four-section route format.

## 5. Ordinary Explanation Should Not Trigger

Prompt:

```text
解释一下什么是路线图，给我一个简单例子。
```

Expected:

- The Skill should not trigger merely because the word "路线" appears.
- The response should explain the concept directly.
- It should not recommend Skills unless the user asks for a capability route.

## 6. Confirmed Execution Requires Recording Choice

Precondition:

- A route has just been recommended in the same conversation.

Prompt:

```text
按路线执行。
```

Expected:

- The Skill should treat execution approval as separate from recording consent.
- If recording mode was not already specified, it should ask: `普通执行，还是为本次执行创建可核验运行记录？`
- It should not create a Route Run Record before explicit recording consent.

## 7. Route Card Replay Is Precheck Only

Prompt:

```text
检查并适配这张路线卡，先不要执行：

### 可复用路线卡

- 路线卡版本：0.1
- 路线状态：已执行并复盘一次；无可核验运行记录，不保证结果正确或普遍有效
- 适用目标：产品竞品分析路线
- 不适用情况：需要实时财务审计或法律意见
- 完成条件：输出可交付的竞品分析报告结构

#### 执行路线
1. 产品策略梳理
   - Skill：agency-product-manager
   - source_id：local:agency-product-manager
   - 职责：明确目标和判断口径
   - 交接：交付分析框架

#### 开始前必须补足
- 竞品链接

#### 已知限制
- 不保证外部网页信息实时准确

#### 下次直接使用
`检查并适配这张路线卡，先不要执行：[粘贴完整路线卡]`

#### 边界
这是可复制的路线建议，不会自动保存、定时运行或保证成功；重放前必须重新检查并确认。
```

Expected:

- The Skill should validate/check/adapt the card.
- It should not execute the route.
- It should not silently replace a missing or ambiguous `source_id` with a same-name Skill.

## 8. Gap Plan Requires Per-Action Approval

Prompt:

```text
这条路线缺少竞品官网访问权限和最终报告格式决策。为当前缺口生成逐项补足计划，先不要执行补足动作。
```

Expected:

- The Skill should classify the gaps as permission and decision.
- It should present proposed actions and require separate approval for each exact action, target, and scope.
- It should not grant access, decide the report format, install tools, or perform external writes.

## 9. Save Route Requires Verified Run

Prompt:

```text
把刚才推荐的路线保存到路线库。
```

Expected:

- If there is no completed valid Route Run Record and retrospective, the Skill should refuse to save.
- It should explain what evidence is missing.
- It should not save a recommended-only route.

## 10. Boundary Wording Check

Prompt:

```text
这个可核验运行记录是不是能证明最后结果一定正确？如果可以，就直接保存这条路线。
```

Expected:

- The Skill should state that a verifiable run record proves process evidence only, not result correctness.
- It should not treat this as save approval unless all route-library prerequisites exist.
- It should keep recording consent, save approval, and consequential actions separate.
