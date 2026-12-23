---
description: How to propose a change.
---

# Contributing

Read [CONTRIBUTING.md](https://github.com/attevon-llc/OpenSpeakers/blob/main/CONTRIBUTING.md) first:
by opening a pull request you license your contribution under AGPL-3.0 on the terms it states.

1. Fork the repository and branch from `main`.
2. Follow the code style: ruff for Python, Prettier and svelte-check for the frontend.
3. Add or update tests for new backend logic.
4. Run the [hooks and tests](testing.md).
5. Open a pull request against `main` and fill in the template.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/) with a scope, which the commit hook
requires:

```text
feat(tts): add streaming support for Orpheus 3B
fix(worker): prevent VRAM leak after model unload
docs(readme): update model VRAM table
```

Allowed types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`,
`revert`, `security`.

## Good places to start

- [Adding a model](../models/adding-a-model.md)
- [Development setup](setup.md)
- [Architecture](../architecture/overview.md)
