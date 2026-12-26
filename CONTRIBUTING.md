# Contributing

## Pick up a work item

Use the [build guide](docs/build-guide.md) for step-by-step instructions and acceptance checks for each work item.

1. Read the dashboard or [roadmap JSON](control_center/roadmap.json). Pick an item whose dependencies are verified and coordinate the assignment in the team's discussion or issue tracker.
2. Start a branch from the agreed base. For concurrent work, keep separate checkouts under the main AutoCARP checkout's `.worktrees/` directory. From the main checkout, use a command such as `git worktree add -b ca-02/reference .worktrees/ca-02 main`.
3. Use each item's **Work area** to avoid edits that overlap. For changes spanning multiple areas, agree on the input and output contract and merge order before implementation.
4. Include the work item ID, changed interfaces, verification commands and outcomes, and any unresolved checks in the review or agent handoff. A later reviewer should be able to reproduce the result from a fresh checkout.

The tracker follows the branch you are viewing. Contributors record evidence for their assigned item with the implementation. The manager maintains the live control center, reconciles tracker updates at integration, and records independent review and demo results on the shared branch.

Once the reference is verified, the runner (CA-03) and analysis (CA-04) can move in parallel. Agree on the manifest and artifact paths first. The runner can use a subprocess fixture while analysis uses the pinned reference outputs.

## Update the control center

Record each new benchmark, interruption and scientific comparison in the [lab notebook](control_center/lab-notes/README.md) alongside the tracker update. Keep separate cohorts and their source links intact.

Edit [roadmap.json](control_center/roadmap.json). Keep IDs stable and add acceptance checks and evidence alongside status changes. Run `python3 control_center/sync_roadmap.py` after changing the roadmap so the offline page shows the same progress.

Keep each stage's demo and related assets under `control_center/stages/<work-item-id>/`, using lowercase IDs. The overview and stage pages both use the roadmap for status, acceptance checks, and verification evidence.

| Status | Meaning |
| --- | --- |
| `ready` | Work can start. Its listed dependencies are verified. |
| `in_progress` | A contributor has picked up the item. |
| `blocked` | Record the concrete blocker in `summary`. |
| `planned` | Scheduled for a later milestone or waiting on a dependency. |
| `verified` | The acceptance checks passed. List the supporting files or commands in `evidence`. |

In a handoff, include the item ID and branch or commit, the files or interfaces affected, the checks you ran, and any outstanding work. Use the acceptance checks to distinguish finished code from verified behavior.
