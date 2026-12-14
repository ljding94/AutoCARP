**AutoCARP architecture for agent-led cardiac electrophysiology workflows.**
The researcher specifies a study and reviews findings through a coding agent.
AutoCARP supplies workflow skills that guide the agent, MCP and CLI interfaces
that expose executable actions, and a shared Python runtime for planning,
execution, analysis, scientific verification, and replay. The runtime invokes
openCARP and carputils and preserves study outputs and provenance. Solid arrows
indicate execution or returned results, and dashed arrows indicate skill
guidance. The schematic depicts the current cell-to-tissue implementation.
Additional simulation workflows, automated figure generation, and PDF study
reporting remain planned.

The figure is 180 × 116 mm with 7–10 pt Arial text on a white background.
PDF contains vector geometry and embedded TrueType fonts. SVG preserves
editable text. PNG is exported at 600 dpi. Journal-specific dimensions,
font requirements, and color profiles should be checked before submission.

Regenerate all three exports with Python and matplotlib using:

```bash
python control_center/assets/architecture.py
```
