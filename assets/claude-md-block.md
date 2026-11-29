<!-- baton:start v8 -->
## Baton
- Workflow: the model is `opusplan`, so plan mode runs on Opus and implementation runs on Sonnet. For any non-trivial task, plan first in plan mode (read, decide, write the plan), then implement after the user approves. Opus is also set as the advisor: during implementation, consult it before changing approach, when stuck, and before declaring done.
- The user's explicit choices (a model, an effort level, `/effort`, "just do it") override this.
- After finishing a task, follow `senior-notes` only if something new came up.
- When the status line shows ⚠ /compact, suggest /compact at a natural break.
<!-- baton:end -->
