# Experimental multiscale studies with an agent

Install the same runtime for MCP and CLI. Alongside `autocarp-researcher`,
register `.agents/skills/autocarp-science` using your host's skill setup path.
The MCP server exposes `list_studies`, `run_study`, `replay_study`, and
`analyze_output`. These supplement the verified original recipe tools.

The agent can use these prompts after checking the pinned environment.
Execution and numerical acceptance are separate: ask for raw evidence and
explicit limitations, and inspect the [real reference demos](../../control_center/stages/ca-09/index.html).

| Study | Request to give your agent |
| --- | --- |
| Cell pacing | Use AutoCARP to pace tenTusscherPanfilov at BCL 400 ms for 1600 ms. Measure APD90, peak Vm and calcium over complete recorded beats. Plot the traces with units and source hashes. Distinguish beat differences from full-state convergence. |
| Restitution | Use the pinned S1S2 study with tenTusscherPanfilov, BCL 600 ms, five prebeats, three conditioning beats, coupling intervals 600 to 400 ms in 50 ms steps. Plot captured APD(n) against preceding DI(n−1). Report missing captures explicitly. |
| Cable calibration | Tune tenTusscherPanfilov cable CV to 0.55 m/s at 200 µm resolution. Preserve iterations. Report achieved CV and gi/ge from results.dat; explain spatial and temporal sampling limits. |
| 3D tissue | Run the pinned Niederer slab with dx 500 µm, dt 20 µs and duration 60 ms. Preserve the upstream parameter/state files. Plot activation and show actual IGB timing. This is one discretization, not a convergence study. |
| Prepared ventricles | With my prepared CARP mesh in µm, run the bounded DrouhardRoberge isotropic organ study for 30 ms. Show voltage frames and first-threshold activation, retaining unactivated nodes. Record anatomy provenance, conductivity and stimulus. Avoid physiological validation claims. |
| State transfer | Pace DrouhardRoberge for 1000 ms at BCL 500 ms, then initialize the prepared ventricular study from its new saved state. Verify model compatibility, the actual simulator load message, and matching frame-zero voltage. |

Organ studies require a supplied mesh prefix with `.pts`, `.elem` and `.lon`.
The evaluation uses [Schuler and Loewe's public biventricular anatomy](https://doi.org/10.5281/zenodo.4419783)
under CC BY 4.0. Its conversion has placeholder fibers; the bounded protocol
uses isotropic conductivities. The large source and simulation outputs stay
under `data/local/` and `runs/`.

For each study ask the agent to preserve original outputs, replay into a fresh
directory, compare numerical artifacts, and link the manifest, figure, plotted
CSV, methods and limitations. General study reporting is agent-authored;
the benchmark's comparison PDF is produced separately by the evaluator.

See [benchmark reproduction](../../evaluation/ca09/README.md) for source pins,
direct-upstream reference preparation, matched tasks and independent scoring.
