<!--
Title: use a Conventional Commit, e.g. `feat(frontend): support tuple returns from helpers`.
Scopes: frontend, ir, passes, backend, sim, cli, viz, web, examples, docs, ci, claude, deps, release.
The "PR checks" workflow validates the title and that every section below is filled in.
-->

## Summary

<!-- What does this change and why? Link issues with "Closes #123". -->

## Changes

<!-- Bullet list of the notable changes. For language features, show the Python input and the Verilog output. -->

## Testing

<!-- How was this verified? e.g. `pytest`, `py2verilog verify examples/foo.py --cycles 2000`, new test cases. -->

## Checklist

- [ ] Tests added or updated (`pytest` passes locally)
- [ ] `ruff check .`, `ruff format --check .` and `mypy` pass
- [ ] Generated Verilog verified against the reference model (`py2verilog verify`) where codegen is affected
- [ ] Golden files reviewed (`python scripts/update_golden.py`, diff inspected) — required if `tests/golden/` changed
- [ ] Docs updated (`README.md`, `docs/language-reference.md`) for user-visible changes
