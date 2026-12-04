# CLAUDE.md

The rules for working in this repository live in its READMEs, and this file keeps no copy of them. Read the sections below at the step they cover:

- **Before changing code:** [README.md](README.md), sections "Build and test" and "Contributing". For webmail work, also read [webmail/brand/README.md](webmail/brand/README.md), on how the webmail is configured, run in development and mocked.
- **Before opening a pull request:** "Contributing" in [README.md](README.md). It covers the fail-first run, the reviews and the checks a pull request needs, and what its description lists.
- **Before releasing:** [README-Release-Guide.md](README-Release-Guide.md), through the `email-canister-release` skill in `.claude/skills/`.

The repository is public and describes the product only: keep the names of deployments, people and mail services out of files, commits and pull request text. `scripts/check-neutral.sh` checks files and commit messages against a list of names kept outside the repository.
