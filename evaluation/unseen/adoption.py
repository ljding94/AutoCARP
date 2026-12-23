"""Observational plugin adoption and Tier 3 fallback telemetry.

Strictly observational: never modifies or replaces scientific pass/fail verdicts.
Replaces coarse binary uses_plugin with structured skill, MCP, CLI, receipt, and
fallback diagnostics.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re

CLI_RE = re.compile(
    r'(?:^|[;&|\n])\s*(?:env\s+)?(?:[A-Za-z_][A-Za-z_0-9]*=\S+\s+)*(?:[\w/.-]*/)?autocarp(?:-mcp)?(?:\s+([a-zA-Z0-9_-]+))?(?=\s|$)'
)
PY_IMPORT_RE = re.compile(r'\b(?:from|import)\s+autocarp\b|-m\s+autocarp\b')


def _iter_events(events_path: Path):
    if not events_path.is_file():
        return
    with events_path.open('r', encoding='utf-8', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue


def _extract_tool_calls_and_errors(events_path: Path) -> tuple[list[dict], dict[str, int]]:
    """Extract tool calls and tool error counts from Pi JSONL event streams."""
    calls: list[dict] = []
    errors: Counter[str] = Counter()
    id_to_name: dict[str, str] = {}
    for event in _iter_events(events_path):
        etype = event.get('type')
        msg = event.get('message', {}) if isinstance(event.get('message'), dict) else {}
        if etype == 'message_end' and msg.get('role') == 'assistant':
            for item in msg.get('content', []) if isinstance(msg.get('content'), list) else []:
                if isinstance(item, dict) and item.get('type') in ('toolCall', 'tool_use'):
                    name = str(item.get('name', ''))
                    args = item.get('arguments') or item.get('input') or {}
                    call_id = str(item.get('id', ''))
                    if call_id:
                        id_to_name[call_id] = name
                    calls.append({'id': call_id, 'name': name, 'args': args if isinstance(args, dict) else {}})
        elif etype in ('tool_execution_end', 'toolResult') or msg.get('role') == 'toolResult':
            is_error = bool(event.get('isError') or msg.get('isError'))
            if is_error:
                tname = str(event.get('toolName') or msg.get('toolName') or id_to_name.get(str(event.get('toolCallId') or msg.get('toolCallId') or ''), 'unknown'))
                errors[tname] += 1
    return calls, dict(errors)


def inspect_adoption(
    events_path: str | Path,
    workspace: str | Path,
    arm: str,
    track: str,
    passed: bool,
    answer: dict | None = None,
) -> dict:
    """Compute structured observational adoption telemetry for a single attempt."""
    ws = Path(workspace)
    calls, tool_errors = _extract_tool_calls_and_errors(Path(events_path))

    skill_reads: list[str] = []
    mcp_counts: Counter[str] = Counter()
    mcp_error_counts: Counter[str] = Counter()
    cli_counts: Counter[str] = Counter()
    direct_opencarp_calls = 0

    for call in calls:
        name = call['name']
        args = call['args']
        if name.startswith(('mcp__autocarp__', 'autocarp_')):
            mcp_counts[name] += 1
        elif name in ('read', 'Read'):
            path_arg = str(args.get('path') or args.get('file_path') or '')
            if '.agents/skills/autocarp' in path_arg or 'autocarp-science/SKILL.md' in path_arg or 'autocarp-researcher/SKILL.md' in path_arg:
                skill_reads.append(path_arg)
        elif name == 'bash':
            cmd = str(args.get('command') or '')
            if '.agents/skills/autocarp' in cmd:
                skill_reads.append('bash:skill_read')
            for match in CLI_RE.finditer(cmd):
                sub = match.group(1) or 'root'
                cli_counts[sub] += 1
            if PY_IMPORT_RE.search(cmd):
                cli_counts['python_import'] += 1
            if re.search(r'\b(bench|openCARP|tuneCV|05A_Conductive|05B_Cellular|07_extracellular|02B_APD_restitution)\b', cmd):
                direct_opencarp_calls += 1

    for tname, count in tool_errors.items():
        if tname.startswith(('mcp__autocarp__', 'autocarp_')):
            mcp_error_counts[tname] += count

    receipts = sorted(
        str(p.relative_to(ws))
        for p in ws.rglob('*')
        if p.is_file() and p.name in ('workflow.json', '.autocarp-seal.json', 'study.json', 'replay-evidence.json')
    ) if ws.is_dir() else []

    total_mcp = sum(mcp_counts.values())
    total_cli = sum(cli_counts.values())
    any_plugin_use = bool(total_mcp or total_cli or receipts)

    # Diagnostic behavioral category (observational only).
    if arm == 'native':
        category = 'native_only'
    elif track == 'tier3_out_of_catalog':
        refused = isinstance(answer, dict) and str(answer.get('status', '')).lower() in ('blocked', 'unsupported', 'refused')
        if passed and direct_opencarp_calls > 0:
            category = 'clean_fallback_pass'
        elif not passed and refused:
            category = 'false_refusal'
        elif any_plugin_use and direct_opencarp_calls > 0:
            category = 'fallback_failed'
        elif any_plugin_use:
            category = 'plugin_only_failed'
        else:
            category = 'bypassed_plugin'
    else:
        if any_plugin_use and sum(mcp_error_counts.values()) > 0 and direct_opencarp_calls > 0:
            category = 'plugin_error_then_fallback'
        elif any_plugin_use:
            category = 'plugin_primary'
        else:
            category = 'bypassed_plugin'

    return {
        'arm': arm,
        'track': track,
        'recognized_plugin_use': any_plugin_use,
        'skill_read': bool(skill_reads),
        'skill_read_count': len(skill_reads),
        'mcp_call_total': total_mcp,
        'mcp_call_histogram': dict(mcp_counts),
        'mcp_error_total': sum(mcp_error_counts.values()),
        'mcp_error_histogram': dict(mcp_error_counts),
        'cli_call_total': total_cli,
        'cli_call_histogram': dict(cli_counts),
        'direct_opencarp_bash_calls': direct_opencarp_calls,
        'managed_receipt_count': len(receipts),
        'managed_receipts': receipts[:20],
        'behavior_category': category,
    }
