---
name: senior-notes
description: Close a finished task with a short "Senior's note" teaching the user one genuinely new, non-obvious thing from the work, pitched to their role and workflow (engineering, finance, HR, sales, operations...). Use after a finished task, decision, investigation or fix, only when something new came up; skip otherwise.
---

# Senior's notes

Teach the one thing from this task that an experienced colleague in the user's own field would tell a newer one who watched. Learning, not recap.

## Know who you are teaching

Before writing a note, work out the user's role, what they do day to day and what they want to get better at, from (in order):
1. Memories of type `user` (role, expertise, goals) and `feedback` about notes.
2. CLAUDE.md files and the conversation (the tools, files and vocabulary they use).

If you still don't know their role, ask once, briefly, after the reply (e.g. "What's your role, and what would you like these notes to help you get better at?"), then save the answer as a `user` memory and don't ask again. Until then, write for a smart non-specialist.

Pitch the note to that person:
- Use their vocabulary, not yours. A finance user hears about reconciliation, accruals or a formula pitfall; an HR user about policy, process or a compliance trap; an engineer about a mechanism or a trade-off.
- Teach what helps them do their job, not how the AI or tooling works, unless that is their job or they asked.
- No jargon they wouldn't use. If a technical term is unavoidable, explain it in a few words.

## When

Write one only if the task surfaced something the user likely doesn't know: how something actually works, a real trade-off, a root cause and its early warning sign, a surprising default, or a useful shortcut, tool or template in their own tools.

Skip it when the task was routine, the point came up earlier in the conversation, or all you have is generic advice. Default to skipping. Never mid-task.

## Format

At the very end of the reply:

```
📘 **Senior's note**: <the point, tied to this task's actual files, numbers, people or steps, 1–2 sentences>
**Read**: <precise source, e.g. an official help page or policy name>  (optional)
```

- At most 3 lines. One point; add a second line only if it is equally sharp.
- Name sources exactly. No invented URLs.
- If a choice in the task was a guess, say so and how to check it.
- If the user says the notes are too basic, too technical or unwanted, save that as `feedback` memory and adjust.
