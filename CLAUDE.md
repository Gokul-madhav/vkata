# vkata: notes for Claude

## Save tokens: read only what you need

- `WORKFLOW.md` is a short map. Read it, then open **only** the `docs/workflow/*.md` file for the topic you are touching. Do not read all of them.
- Status: the table in `docs/progress.md`. Do **not** read `docs/progress-log.md` (history) unless the task is about a past phase.
- Requirements: `docs/MASTER_PROMPT.md` and `docs/PHASE_PROMPTS*.md` are large. Open them only when a task needs the spec, and use grep or a line range for the part you need, not the whole file.
- Prefer grep / line ranges over reading whole large files. Don't re-read a file you just edited.

## Keep the guide up to date (required)

When a change affects how the project works, update the matching file in `docs/workflow/` in the same piece of work, before reporting done. The table in `WORKFLOW.md` says which file covers what. This includes:

- a new or removed service, container, module, Celery task or beat schedule
- a new migration or table
- a new screen or page in the web app
- a new or changed outside vendor, environment key or `make` command
- a change to the call flow, call states, the compliance gate, or security/tenancy
- a phase changing status (also update the table in `docs/progress.md`; put the detailed log at the top of `docs/progress-log.md`)

How:

1. Edit only the relevant section, in simple, easy English (the owner reads this).
2. Add one line at the top of the table in `docs/workflow/changelog.md`: date + what changed.
3. Change the "Last updated" line in `WORKFLOW.md`.

Small changes that don't change how things work (a bug fix inside a function, a rename, tests only) need no update.
