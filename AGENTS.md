# CarpAgent project instructions

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](src/carpagent/control_center/roadmap.json). Use the work item ID in your branch and handoff.

- Keep scientific and execution rules in the Python core so the CLI and future MCP server share them.
- Work in a separate branch or worktree for each active assignment. Coordinate overlapping paths and shared interfaces before editing them.
- Run `uv run --locked python -m unittest discover -s tests -v` and report any simulation or agent checks you could not run.
- Use pinned upstream sources for reference results. Record the precise tutorial revision, simulator and carputils versions, resolved configuration, and evidence used for each numerical assertion.
- Keep local simulation outputs in `runs/` and untracked inputs in `data/local/`. Commit only small, redistributable fixtures with recorded provenance.
- Update the tracker in the same change as the implementation or verification evidence. Use the status definitions in [CONTRIBUTING.md](CONTRIBUTING.md).
