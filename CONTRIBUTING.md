# Contributing

Five people, two AI tools, one repo. These rules keep it coherent.

## Branches and pull requests

- Nothing lands on `main` without a pull request and green CI. GitHub cannot
  enforce this on a private repo under a free personal account, so it is a
  team rule until the repo moves to an org or plan that allows branch
  protection (or goes public).
- Branch names: `spec/<feature>` for spec documents, `feat/<feature>` (or
  `feat/<feature>/<task-id>` when several people work one spec) for code,
  `fix/<short-name>` for small fixes that need no spec.
- One PR per spec document phase, or per one to three tasks. Small PRs get
  reviewed; big ones rot.
- Squash merge. The squash title becomes the commit message: imperative,
  under 72 characters, e.g. `Add candidate review queue (spec 3, tasks 2.1-2.3)`.
- Fill in the PR template. The spec path and task ids are not optional.
- Every non-draft PR gets an automatic Claude review (`.github/workflows/
  claude-code-review.yml`) posted as inline comments. It is a first pass;
  it does not replace the teammate review above. Mention `@claude` in a PR
  or issue comment to ask it something. Both run on a subscription token
  stored as the `CLAUDE_CODE_OAUTH_TOKEN` secret; if reviews stop, the
  token has expired and a repo admin regenerates it with `claude setup-token`.

## Spec approval, as a team

The `AGENTS.md` rules say "the user approves" each phase. In a team, that
means:

1. The author drafts the document with their tool of choice and opens a
   `spec/<feature>` PR.
2. At least one other teammate reviews it like code. Requirements are
   reviewed for testability and scope; design for buildability; tasks for
   order and size.
3. When the PR is approved, the author adds `**Status:** approved (YYYY-MM-DD)`
   under the title and merges.
4. Only then does the next phase start. Kiro users who approved in chat still
   go through the PR; the status line is what both tools check.

Changing an approved document is normal when implementation finds a gap, but
it is a visible change in the PR, called out under "Spec deviations".

## Local setup

See the README quick start. Install pre-commit once (`uv tool install
pre-commit && pre-commit install`); it runs Ruff, Prettier and ESLint on the
files you touch. mypy and the tests run in CI and should be run locally before
pushing.

## Working with the AI tools

- Read `AGENTS.md` once yourself. It is what your tool follows.
- Keep `.kiro/steering/` true. If you change a convention, change it there in
  the same PR, or the next session will undo your work.
- Do not let a tool "just build it". If there is no approved `tasks.md`, the
  answer is a spec.
- Personal tool config stays out of git: `.claude/settings.local.json`,
  editor settings, MCP servers with credentials.

## Tooling: where agents, skills, MCP and hooks go

The two tools never read each other's config, so nothing here can collide.
The cost is that some things exist twice.

| Addition | Claude Code | Kiro | Shared? |
|---|---|---|---|
| Skills | `.claude/skills/<name>/SKILL.md` | `.kiro/skills/<name>/SKILL.md` | Same `SKILL.md` format. Write a generic skill once and symlink it into the other folder. |
| Agents | `.claude/agents/<name>.md` | `.kiro/agents/<name>.md` | Different front matter; keep separate. |
| MCP servers | `.mcp.json` at repo root | `.kiro/settings/mcp.json` | Same `mcpServers` key, different option names. Maintain both. |
| Hooks | `hooks` in `.claude/settings.json` | `.kiro/hooks/*.kiro.hook` | Separate. |
| Always-on rules | `AGENTS.md` (imported by `CLAUDE.md`) | `AGENTS.md` + `.kiro/steering/` | One source already. |
| Conditional rules | `.claude/rules/*.md` with `paths:` | steering with `inclusion: fileMatch` | Mirror by hand (see `CLAUDE.md`). |

Rules:

- Do not copy the `/spec-*` skills into `.kiro/skills/`. Kiro has its own
  spec workflow; two would compete.
- MCP servers that need credentials reference them as `${VAR}` in both files
  and document the variable in the owning service's `.env.example`
  (`backend/services/<service>/.env.example`). Never commit a token.
- Personal setup stays out of git: `.claude/settings.local.json` (ignored)
  and `~/.kiro/` for Kiro.
- When you add a skill, agent, MCP server or hook, mention it in the PR so
  the other camp can mirror it if it matters to them.

## Languages and RTL

Every string goes through i18n with `en`, `ar` and `he` entries. Machine
translation is fine for a first pass; JSON cannot hold comments, so list
unreviewed keys in `docs/translations-to-review.md` until a native speaker
signs off. UI PRs include a screenshot in at least one RTL language.

## Secrets and data

No credentials in the repo, ever. No real candidate data in fixtures, tests,
or screenshots. Use invented names.
