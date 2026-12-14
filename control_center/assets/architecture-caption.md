**AutoCARP architecture for agent-led cardiac electrophysiology workflows.**
The researcher specifies a study and reviews findings through a coding agent.
AutoCARP supplies workflow skills that guide the agent, MCP and CLI interfaces
that expose executable actions, and a shared Python runtime for planning,
execution, analysis, scientific verification, and replay. The runtime invokes
openCARP and carputils and preserves study outputs and provenance. Solid arrows
indicate execution or returned results, and dashed arrows indicate skill
guidance. The lower panels show outputs reproduced from the pinned cell-to-tissue
tutorial using the Drouhard–Roberge model. The map shows membrane voltage in
default-initialized tissue at 10 ms. The white marker identifies the node
at (5, 5) mm used for the 0–50 ms voltage trace. The schematic depicts the
current cell-to-tissue implementation.
Additional simulation workflows, automated figure generation, and PDF study
reporting remain planned.

The figure is 180 × 158 mm with 7–10 pt Arial text on a white background.
PDF contains vector geometry, original vector pictograms, embedded TrueType
fonts, the official openCARP PNG logo, and a 600 dpi voltage-map layer.
SVG preserves editable text and vector icons.
PNG is exported at 600 dpi. The openCARP logo is reproduced from its
[official source](https://opencarp.org/download/logos). See
[artwork and data provenance](artwork-sources.md). Journal-specific dimensions,
font requirements, and color profiles should be checked before submission.

Regenerate all three exports with Python and matplotlib using:

```bash
uv run --locked --with matplotlib==3.11.2 python control_center/assets/architecture.py
```

To replace the bundled sample data with outputs from another verified run of
the pinned recipe, use:

```bash
uv run --locked --with matplotlib==3.11.2 python control_center/assets/architecture.py \
  --run-dir /absolute/path/to/verified/run
```

The preview extractor reruns the scientific analyzer and reads the actual
IGB voltage frames and mesh coordinates. Its provenance is saved beside the
compact numerical fixture.
