# AutoCARP

Skills, MCP, and CLI for reproducible openCARP simulations.

AutoCARP is a local workflow layer for cardiac electrophysiology research with [openCARP](https://opencarp.org/) and [carputils](https://opencarp.org/about/opencarp-ecosystem). The first milestone is a reproducible comparison of default and saved-state tissue initialization using the [upstream cell-to-tissue tutorial](https://opencarp.org/documentation/examples/02_ep_tissue/03b_study_prep_init).

## Run locally

With Python 3.11 or newer and `uv` available:

```sh
uv sync --locked
uv run --locked autocarp dashboard
```

Open the [control center](http://127.0.0.1:8765). It shows the current milestone, dependencies, acceptance checks, and implementation evidence for this checkout. Refresh after pulling or editing the tracker.

```sh
uv run --locked autocarp doctor --json
uv run --locked python -m unittest discover -s tests -v
```

`doctor` detects `openCARP` and `bench` on PATH and checks for `carputils` in the Python environment that launched it. It returns exit code 1 if a dependency is missing. Discovery leaves binary identity and version verification to the forthcoming reference workflow. See the [official upstream installation instructions](https://opencarp.org/download/installation).

## Work on the project

- [Contributor guide](CONTRIBUTING.md) for taking a work item, using a worktree, and handing work off.
- [Project instructions for agents](AGENTS.md) and a [project-local skill](.agents/skills/autocarp/SKILL.md).
- [Architecture and test plan](docs/implementation.md) for the first workflow and release gates.
- [Roadmap data](src/autocarp/control_center/roadmap.json) for the dashboard. This is the shared source of progress for the checkout.

The CLI currently provides discovery and the control center. The pinned reference run, simulation runner, result validation, and MCP server are tracked as upcoming work. OpenCARP is installed separately under its [upstream terms](https://opencarp.org/download/license).
