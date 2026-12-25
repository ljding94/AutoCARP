# AutoCARP project instructions

AutoCARP is an installable plugin that helps researchers set up openCARP and run routine multiscale cardiac simulations from their coding agent. The [product spec](docs/implementation.md) defines the intended experience and the verified MVP scope.

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](control_center/roadmap.json). Use the work item ID in your branch and handoff.

- Keep scientific and execution rules in the Python core shared by the CLI and MCP server. Reuse the researcher skill across hosts.
- Distinguish plugin installation and discovery, openCARP setup and readiness, and verified execution of each supported recipe.
- Work in a separate branch or worktree for each active assignment. Coordinate overlapping paths and shared interfaces before editing them.
- Run `uv run --locked python -m unittest discover -s tests -v` and report any simulation or agent checks you could not run.
- Follow the project owner’s current model restrictions before any model selection or launch. Consult the private list in runs/coordination/model-allowlist.md in the main checkout when present. Keep historical runs pinned. Pause the [four-attempt development gate](evaluation/multimodel/README.md) when its profiles are ineligible. Document and validate any new gate separately before broader evaluations. Inspect independent acceptance, helper adoption and resource use; expand to a small breadth check only after this gate passes. Preserve interrupted campaigns and their failures. Do not restart a mass benchmark on every plugin revision.
- Use pinned upstream sources for reference results. Record the precise tutorial revision, simulator and carputils versions, resolved configuration, and evidence used for each numerical assertion.
- Keep local simulation outputs in `runs/` and untracked inputs in `data/local/`. Commit only small, redistributable fixtures with recorded provenance.
- Update the tracker in the same change as the implementation or verification evidence. Use the status definitions in [CONTRIBUTING.md](CONTRIBUTING.md).
- Give the user an inspectable [demo for each stage](docs/build-guide.md#show-a-demo-at-each-stage), with actual simulation results for stages that exercise a recipe.
