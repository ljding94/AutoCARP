"""Check exact CA-20 reference values for explicitly selected tracks."""
import argparse
import hashlib
import json
from pathlib import Path

from evaluation.unseen.design import ALL_TRACKS, designs

SUMMARY = Path(__file__).resolve().parents[2] / 'control_center/stages/ca-20/reference-summary.json'


def compare(root: Path, tracks=ALL_TRACKS) -> dict:
    baseline = json.loads(SUMMARY.read_text())
    provenance = json.loads((root / 'provenance.json').read_text())
    raw = (root / 'expected.json').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != provenance['expected_sha256']:
        raise ValueError('Reference digest mismatch')
    if set(provenance['tracks']) != set(tracks):
        raise ValueError('Reference tracks differ from requested tracks')
    software = provenance['software']
    pinned = baseline['software']
    if (software['openCARP']['build'] != pinned['openCARP']['build']
            or software['upstream_example_revision'] != pinned['upstream_example_revision']):
        raise ValueError('Reference build or tutorial revision differs')
    actual = json.loads(raw)
    tasks = designs(tuple(tracks))
    if set(actual) != {task['id'] for task in tasks}:
        raise ValueError('Reference task inventory differs')
    results = {}
    for task in tasks:
        key = task['id']
        # JSON encoding distinguishes false from 0 and rejects nonfinite numbers.
        observed = json.dumps(actual[key], sort_keys=True, allow_nan=False)
        expected = json.dumps(baseline['expected'][key], sort_keys=True, allow_nan=False)
        results.setdefault(task['track'], {})[key] = observed == expected
    return {'expected_sha256': digest, 'exact_matches': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--tracks', nargs='+', choices=ALL_TRACKS, default=ALL_TRACKS)
    args = parser.parse_args()
    report = compare(args.root, args.tracks)
    print(json.dumps(report, indent=2))
    raise SystemExit(int(any(False in group.values() for group in report['exact_matches'].values())))
