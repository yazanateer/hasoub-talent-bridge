# Hasoub Talent Bridge

@AGENTS.md
@.kiro/steering/product.md
@.kiro/steering/tech.md
@.kiro/steering/structure.md

## Claude Code specifics

The workflow phases in `AGENTS.md` map to these commands (committed in
`.claude/skills/`):

| Phase | Command |
|-------|---------|
| 1 | `/spec-requirements <feature> [idea]` |
| 2 | `/spec-design <feature>` |
| 3 | `/spec-tasks <feature>` |
| 4 | `/spec-execute <feature> [task-id]` |
| 4 (batch) | `/spec-execute-all <feature>` |
| – | `/spec-status` |

Run `claude` from the repo root so the skills are discovered.

A Kiro steering file may carry `inclusion: fileMatch` front matter. Claude Code
ignores that. To mirror one, add `.claude/rules/<name>.md` with a matching
`paths:` glob whose body says to read that steering file first.
