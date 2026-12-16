"""Run or summarize a prepared second-stage campaign over read-only exports."""
import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import shutil

from convert_instances import attach, cpu_model, run_parallel, write_json
from solve_instance import solve_one


def analysis_row(batch, row, plan):
    """Pair configurations by original input and charge both stages exactly once."""
    task = row['id']
    backend = plan['backend']
    r = dict(row, instance=row['family'] + '/' + task.rsplit('/', 1)[-1],
             solver=backend['solver'], encoding_status=row['status'],
             memory_budget_gib=backend.get('memory_gib'), verify_budget_seconds=backend.get('verify_seconds'),
             workers=plan['workers'], encoding_workers=plan.get('encoding_workers'))
    r['encode_host'] = r.pop('host', None)
    r['encode_cpu'] = r.pop('cpu', None)
    r['encode_peak_rss_bytes'] = r.pop('peak_tree_rss_bytes', None)
    path = batch / task / 'result.json'
    if row['status'] != 'ENCODED':
        r['termination_phase'] = row.get('termination_phase') or 'encoding'
    elif not path.exists():
        r['status'] = 'NOT_RUN'
    else:
        result = json.loads(path.read_text(encoding='utf8'))
        if result.get('id', task) != task or result.get('solver', r['solver']) != r['solver']:
            raise ValueError('Mismatched task or solver: ' + task)
        if any(key in result and result[key] != float(row[key]) for key in ('encode_wall_seconds', 'budget_seconds')):
            raise ValueError('Mismatched encoding time or budget: ' + task)
        r.update(result)
        phases = result.get('phase_seconds', {})
        r['backend_seconds'] = phases.get('backend')
        r['hardening_seconds'] = phases.get('hardening')
        r['hardened_clauses'] = (result.get('hardening') or {}).get('hardened')
    for key in ('encode_peak_rss_bytes', 'peak_tree_rss_bytes'):
        if r.get(key) in ('0', 0):
            r[key] = None
    elapsed = r.get('total_wall_seconds')
    if elapsed is not None:
        r['including_verify_seconds'] = elapsed + r['verify_wall_seconds']
    r['verified_optimal'] = (r['status'] == 'OPTIMAL' and r.get('verified') is True
                             and elapsed is not None and 0 <= elapsed <= float(r['budget_seconds']))
    return r


def summarize(batch, plan):
    """Join per-task results to all planned rows, including failed conversions."""
    statuses = Counter()
    by_variant = {}
    fields = ('id instance family representation variant solver encoding_status status verified verified_optimal objective_exact '
              'maxsat_cost encode_wall_seconds setup_seconds hardening_seconds backend_seconds solve_wall_seconds '
              'total_wall_seconds verify_wall_seconds including_verify_seconds budget_seconds '
              'verify_import_seconds formula_read_seconds model_check_seconds recovery_seconds original_verify_seconds '
              'remaining_after_encoding_seconds solve_budget_seconds verify_budget_seconds memory_budget_gib '
              'encoding_workers workers encode_host host encode_cpu_model cpu_model encode_cpu cpu '
              'encode_peak_rss_bytes peak_tree_rss_bytes variables hard soft bytes top_weight '
              'preprocess_seconds domain_before domain_after decomposition_effective interval_rows fixed_cost hardened_clauses '
              'termination termination_phase solver_returncode error').split()
    with (batch / 'solving_results.csv').open('w', encoding='utf8', newline='') as f:
        writer = csv.DictWriter(f, fields, extrasaction='ignore')
        writer.writeheader()
        for row in plan['tasks']:
            result = analysis_row(batch, row, plan)
            writer.writerow(result)
            statuses[result['status']] += 1
            group = by_variant.setdefault(row['variant'], dict(planned=0, verified_optimal=0))
            group['planned'] += 1
            group['verified_optimal'] += result['verified_optimal']
    encoded = Counter(row['status'] for row in plan['tasks'])
    summary = dict(profile=plan['profile'], solver=plan['backend']['solver'],
                   planned=len(plan['tasks']), by_variant=by_variant,
                   verified_optimal=sum(v['verified_optimal'] for v in by_variant.values()),
                   encoding=dict(encoded), statuses=dict(statuses))
    write_json(batch / 'summary.json', summary)
    print(json.dumps(summary), flush=True)
    return statuses


def run(batch, plan):
    spec = plan['backend']
    attach(spec['repo'])
    model = ' / '.join(cpu_model())
    if not shutil.which(spec['command'][0]):
        raise FileNotFoundError(spec['command'][0])
    os.environ.pop('UWRFLAGS', None)
    ready = [row for row in plan['tasks'] if row['status'] == 'ENCODED']
    if any((batch / r['id']).exists() for r in ready):
        raise FileExistsError('Use a new output for another run, or summarize this batch')
    source = Path(plan['source'])

    def one(row, cpu, stop):
        task = row['id']
        out = batch / task
        try:
            result = solve_one(source / row['formula'], out, stop, cpu=cpu, model=model, **spec)
        except Exception as exc:
            out.mkdir(parents=True, exist_ok=True)
            result = dict(status='ERROR', cpu=cpu, error=repr(exc))
            write_json(out / 'result.json', result)
        print(task, result['status'], result.get('total_wall_seconds'), flush=True)

    run_parallel(dict(plan, tasks=ready), one)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['run', 'summarize'])
    parser.add_argument('batch', type=Path)
    args = parser.parse_args()
    root = args.batch.resolve()
    campaign = json.loads((root / 'plan.json').read_text(encoding='utf8'))
    if args.action == 'run':
        run(root, campaign)
    statuses = summarize(root, campaign)
    if statuses.keys() & {'ERROR', 'INVALID', 'NOT_RUN', 'INTERRUPTED', 'VERIFY_TIMEOUT', 'VERIFY_OOM'}:
        raise SystemExit(1)
