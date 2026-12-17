"""Discover candidate log/path evidence without rerunning or regrading CA-16."""
import argparse
import hashlib
import json
from pathlib import Path

MARKER = b'read_sv(): Initialization using file:'
MAX_LOG = 20 * 1024 * 1024


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def confined(root, relative):
    candidate = root / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts or not candidate.resolve().is_relative_to(root) or candidate.is_symlink():
        raise ValueError('Case path escapes frozen primary archive')
    return candidate.resolve()


def audit(campaign_root, output):
    campaign = Path(campaign_root).resolve()
    primary = campaign / 'primary'
    destination = Path(output).absolute()
    if destination.exists() or destination.is_symlink() or destination.resolve().is_relative_to(primary):
        raise ValueError('Audit output must be fresh and outside frozen primary archive')
    source = primary / 'summary.json'
    summary = json.loads(source.read_text())
    before = {str(source): sha(source)}
    findings = []
    for case in summary['cases']:
        folder = confined(primary, case['case_path'])
        verification = folder / 'verification.json'
        before[str(verification)] = sha(verification)
        frozen = json.loads(verification.read_text())
        raw = frozen.get('raw') or {}
        details = frozen.get('check_details', {})
        original = folder / 'workspace/original'
        if 'state_loaded' not in raw and 'unambiguous' not in json.dumps(details) and 'unambiguous' not in json.dumps(raw):
            continue
        logs = []
        skipped = []
        for path in sorted(original.rglob('*')):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ('.log', '.stdout', '.out', '.txt'):
                continue
            if not path.resolve().is_relative_to(original.resolve()):
                raise ValueError('Log path escapes original workspace')
            if path.stat().st_size > MAX_LOG:
                skipped.append(path.relative_to(original).as_posix()); continue
            if MARKER in path.read_bytes():
                logs.append({'path': path.relative_to(original).as_posix(), 'sha256': sha(path), 'load_marker_found': True})
        expected = sorted(p.relative_to(original).as_posix() for p in (original / 'heart').rglob('vm.igb') if p.is_file())
        actual = sorted(p.relative_to(original).as_posix() for p in original.rglob('vm.igb') if p.is_file())
        findings.append({'case_path': case['case_path'], 'arm': case.get('arm'), 'frozen_passed': frozen['passed'],
                         'frozen_raw_state_loaded': raw.get('state_loaded'), 'frozen_raw_protocol_arrays': frozen['checks'].get('raw_protocol_arrays'),
                         'candidate_load_logs': logs, 'oversized_logs_not_scanned': skipped,
                         'expected_heart_vm_paths': expected, 'all_original_vm_paths': actual,
                         'interpretation': 'Candidate evidence only. A marker may describe a probe or different run; attribution and raw-data acceptance require independent review.'})
    after = {path: sha(path) for path in before}
    if before != after:
        raise ValueError('Frozen scoring source changed during audit')
    result = {'schema_version': 1, 'scope': 'CA-16 evidence discovery, separate from frozen primary scoring',
              'primary_reruns': 0, 'regrading': False, 'source_hashes_before': before, 'source_hashes_after': after,
              'sources_unchanged': True, 'findings': findings, 'scientific_verification': 'not_performed'}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('x') as stream:
        json.dump(result, stream, indent=2); stream.write('\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campaign', required=True); parser.add_argument('--output', required=True)
    args = parser.parse_args(); result = audit(args.campaign, args.output)
    print(json.dumps({'sources_unchanged': result['sources_unchanged'], 'findings': len(result['findings']), 'regrading': False}))
