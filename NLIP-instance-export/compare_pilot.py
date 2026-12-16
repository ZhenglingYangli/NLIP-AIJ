"""Report concurrency and paired WMaxCDCL results from one pilot allocation."""
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import median
import sys


def peak_concurrency(events):
    active = peak = 0
    for _, change in sorted(events):
        active += change
        peak = max(peak, active)
    return peak


def load_group(root, workers):
    batch = root / str(workers) / 'pilot/WMAXCDCL/source'
    with (batch / 'solving_results.csv').open(encoding='utf8', newline='') as stream:
        rows = {row['id']: row for row in csv.DictReader(stream)}
    events, backend = [], []
    for task, row in rows.items():
        if row['encoding_status'] != 'ENCODED':
            continue
        folder = batch / task
        if row['status'] == 'NOT_RUN':
            continue
        result = json.loads((folder / 'result.json').read_text(encoding='utf8'))
        if 'started_monotonic' not in result:
            continue
        start = result['started_monotonic']
        end = start + result['solve_wall_seconds'] + result['verify_wall_seconds']
        if end > start:
            events.extend([(start, 1), (end, -1)])
        if row['backend_seconds']:
            phases = json.loads((folder / 'progress.json').read_text(encoding='utf8'))['history']
            at = next(p['at'] for p in phases if p['phase'] == 'backend')
            backend.extend([(at, 1), (at + float(row['backend_seconds']), -1)])
    peak = peak_concurrency(events)
    if peak != workers:
        raise ValueError(f'Requested {workers} workers, measured {peak}')
    elapsed = max(events)[0] - min(events)[0]
    occupied = -sum(at * change for at, change in backend)
    print(f'{workers} workers, peak {peak}, backend peak {peak_concurrency(backend)}, '
          f'backend mean {occupied/elapsed:.2f}, '
          f'{elapsed:.3f}s, {len(events)/2/elapsed:.3f} tasks/s')
    return rows


def compare(left, right):
    if left.keys() != right.keys():
        raise ValueError('Different pilot tasks')
    objectives = {}
    first = next(iter(left))
    ratio_label = right[first]['workers'] + '/' + left[first]['workers']
    for row in [*left.values(), *right.values()]:
        if row['verified_optimal'] == 'True':
            if objectives.setdefault(row['instance'], row['objective_exact']) != row['objective_exact']:
                raise ValueError('Conflicting verified objectives for ' + row['instance'])
    for encoding in ('OH', 'UNA', 'BIN', 'BIN+D'):
        ids = [i for i in left if left[i]['representation'] == encoding]
        if not any(left[i]['backend_seconds'] and right[i]['backend_seconds'] for i in ids):
            raise ValueError('Missing paired backend runs for ' + encoding)
        both = [i for i in ids if left[i]['verified_optimal'] == right[i]['verified_optimal'] == 'True']
        print(encoding, 'paired optimal', len(both), '/', len(ids))
        for group in (left, right):
            print(group[ids[0]]['workers'], Counter(group[i]['status'] for i in ids),
                  'verified optimal', sum(group[i]['verified_optimal'] == 'True' for i in ids))
        for field in ('solve_wall_seconds', 'backend_seconds', 'total_wall_seconds'):
            ratios = [float(right[i][field]) / float(left[i][field]) for i in both
                      if float(left[i][field] or 0) > 0 and float(right[i][field] or 0) > 0]
            print(field, 'median', ratio_label, round(median(ratios), 3) if ratios else 'NA', 'n', len(ratios))


if __name__ == '__main__':
    root = Path(sys.argv[1])
    compare(load_group(root, 30), load_group(root, 60))
