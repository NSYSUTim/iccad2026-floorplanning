"""Check completed evidence and frozen production sources; no solves."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    folder = ROOT/'results/fair_comparison'
    protocol = json.loads((folder/'PROTOCOL.json').read_text())
    protocol_hash = hashlib.sha256((folder/'PROTOCOL.json').read_bytes()).hexdigest()
    for name, expected in protocol['source_sha256'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == expected, name
    analysis = json.loads((folder/'analysis.json').read_text())
    assert analysis['protocol_sha256'] == protocol_hash
    calls = 0
    for p in analysis['points']:
        assert len(p['run_directories']) == 3
        for directory in p['run_directories']:
            base = ROOT/directory
            accepted = json.loads((base/'acceptance.json').read_text())
            meta = json.loads((base/'metadata.json').read_text())
            assert accepted['resource_ok'] and accepted['returncode'] == 0
            assert meta['protocol_sha256'] == protocol_hash
            assert meta['cpu_affinity'] == [0]
            rows = [json.loads(line) for line in (base/'cases.jsonl').read_text().splitlines()]
            assert {r['test_id'] for r in rows} == set(range(100)) and len(rows) == 100
            assert all(r['is_feasible'] and r['nonnegative_finite'] and r['input_unchanged'] and not r.get('error') for r in rows)
            weights = [math.exp((r['block_count']-120)/12) for r in rows]
            score = sum(r['cost']*w for r, w in zip(rows, weights))/sum(weights)
            assert abs(score-json.loads((base/'summary.json').read_text())['total_score']) < 1e-12
            calls += len(rows)
    assert calls == 3300
    s = json.loads((folder/'sensitivity.json').read_text())
    assert s['official_metric_replay_matches'] == calls
    q = json.loads((ROOT/'results/contact_canonicalization/audit.json').read_text())
    assert len(q['public_runs']) == 6 and all(v['worse'] == 0 for v in q['public_runs'])
    assert len(q['stress']) == 24
    validation = json.loads((ROOT/'results/contact_canonicalization/validation.json').read_text())
    assert validation['passed'] == 3
    report = {'frozen_source_files_verified': len(protocol['source_sha256']), 'protocol_sha256': protocol_hash,
        'accepted_runs': 33, 'saved_calls': calls, 'official_sensitivity_replays': calls,
        'prototype_paired_public_runs': 6, 'prototype_new_tests_passed': 3,
        'fixed_default_changed': False, 'official_evaluator_modified': False,
        'notes': ['Metadata functional_compatibility_ok is populated only for pilot runs; false on full runs is not a solve failure.',
                  'Frozen source set predates the optional numerical postprocessor and closeout documentation.'],
        'closeout_report_sha256': hashlib.sha256((ROOT/'docs/RESEARCH_CLOSEOUT_REPORT.md').read_bytes()).hexdigest()}
    (folder/'closeout_verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__': main()
