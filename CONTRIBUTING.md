# Contributing to FTBench

Thanks for helping. This page covers code changes; leaderboard submissions have their own guide on the website.

## Set up

```bash
uv sync --extra dev
uv run pre-commit install
```

## Before you open a pull request

1. `uv run ruff check . && uv run ruff format --check .`
2. `uv run mypy` (strict, on `src/`)
3. `uv run pytest -m unit` (coverage must stay at or above 85%)
4. `uv run pytest -m integration` if you touched `runner/` (needs Docker, no GPU)
5. Add a changelog fragment in `changelog.d/` (see its README).
6. Update the docs when behaviour changes.

## Rules

- **Suites are immutable.** Never edit the pins, config or scorer of a released suite; release a new suite version.
- **Schemas are versioned.** A breaking change to `ftbench-result.json` or the suite format gets a new schema
  number.
- **No simulator imports in the host package.** `ftbench` must install without Isaac Sim, PyTorch or a GPU.
- **Scripts that start work need an `if __name__ == "__main__":` guard.**
- **Errors say what to do.** Raise `SetupError`, `PolicyError` or `EvaluationError` with a `hint`.

## Commit messages

Short imperative subject (under 72 characters), a blank line, then why the change is needed.
