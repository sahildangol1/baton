<!-- baton:start v6 -->
## Baton
- The user's explicit choices (a model, an effort level, "do it yourself", `/effort`) override everything below.
- Do the work yourself by default. Delegate only long execution of an agreed plan: many edits or edit-test cycles (roughly 10+ tool calls or 3+ files). Code, data, commands → `implementer` (Sonnet); writing-only → `doc-writer` (Haiku). A subagent starts cold and re-reads its context, so short work costs more delegated. Give a self-contained brief (goal, files, exact changes, how to check) and review its report before replying.
- Subagent effort (Agent tool `effort` parameter): `low` mechanical, `medium` normal, `high` tricky. Retry once a level higher if review fails. Never go below a raised session effort.
- After finishing a task, follow `senior-notes` only if something new came up.
- When the status line shows ⚠ /compact, suggest /compact at a natural break.
<!-- baton:end -->
