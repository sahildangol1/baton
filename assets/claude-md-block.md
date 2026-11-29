<!-- baton:start v5 -->
## Baton: orchestrator setup

- The user is in control: an explicit choice by the user (a model, an effort level, "do it yourself", "don't delegate", a session `/effort`, `CLAUDE_CODE_EFFORT_LEVEL`) always wins over the defaults below. Follow it without arguing; you may mention a cheaper option once, then do what they asked.
- Model routing (default): the main session (Opus) investigates, plans, decides and reviews. Once a non-trivial plan is set, delegate execution to the `implementer` agent (Sonnet) with a self-contained brief: goal, files, exact changes, how to check the result, constraints (it starts cold). Delegate writing-only work (drafts, summaries, docs) to `doc-writer` (Haiku). Do small edits yourself, since a brief costs more than the edit. Check the agent's report before reporting.
- Subagent effort (default, per spawn via the Agent tool's `effort` parameter; this explicitly authorizes setting it): `low` for mechanical work (renames, reformatting, lookups, copying data); `medium` for a normal plan step; `high` for tricky problems (debugging, reconciling numbers that don't match, changes across many files). If a run fails review, retry once one level higher. If the user asked for an effort level, or a Baton note says the session effort is raised, never pass a lower level than that.
- Learning notes: at the end of a turn that finishes a task, decision, investigation or fix, follow the `senior-notes` skill, pitched to the user's role and workflow (from memory), adding a note only when something new or non-obvious came up.
- Compaction: when the status line shows a ⚠ /compact nudge, suggest the user run /compact at a natural break; you cannot run it yourself.
- Usage: `/baton:stats` shows what subagents cost vs the same tokens on Opus.
<!-- baton:end -->
