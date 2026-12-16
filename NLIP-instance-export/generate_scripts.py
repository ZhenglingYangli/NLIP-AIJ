"""Prepare one solver campaign from an existing NLIP export. Never submit or solve."""
import argparse
import csv
import json
from pathlib import Path

from convert_instances import HERE, revision, write_json, write_submission
from solve_instance import backend


def encoding_details(source, row, task, export):
    """Keep the actual encoding diagnostics from both old and new exports."""
    data = json.loads((source / row['id'] / 'result.json').read_text(encoding='utf8'))
    if (data['status'] != row['status'] or data.get('memory_budget_gib', export['memory_gib']) != export['memory_gib']
            or (export['profile'] == 'formal' and data['budget_seconds'] != export['seconds'])
            or float(row['budget_seconds']) != data['budget_seconds']
            or float(row['encode_wall_seconds']) != data['encode_wall_seconds']):
        raise ValueError('Encoding result disagrees with its plan or CSV: ' + row['id'])
    stats = data.get('encoding_stats', {})
    projection = stats.get('projection', {})
    constraints = stats.get('constraints', {})
    row.update(representation=task['encoding'] + ('+D' if task['options'].get('use_decomposition') else ''),
               encode_cpu_model=' / '.join(data.get('cpu_model', [])),
               termination=data.get('termination'), termination_phase=data.get('termination_phase'),
               preprocess_seconds=data.get('timings', {}).get('preprocess'),
               domain_before=projection.get('before'),
               domain_after=projection.get('after_linear', projection.get('after_objective')),
               decomposition_effective=stats.get('decomposition_effective'),
               interval_rows=constraints.get('interval_rows', 0) if stats else None,
               fixed_cost=stats.get('excess', {}).get('fixed_cost', 0) if stats else None)


def prepare(args):
    source = args.source.resolve()
    export = json.loads((source / 'plan.json').read_text(encoding='utf8'))
    tasks = {t['id']: t for t in export['tasks'] if t['task'] == 'optimization'}
    with (source / 'encoding_results.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = [row for row in csv.DictReader(f) if row['id'] in tasks]
    if len(rows) != len(tasks) or {r['id'] for r in rows} != tasks.keys():
        raise ValueError('Incomplete or duplicate conversion records')
    for key, selected in [('variant', args.variants), ('id', args.ids)]:
        if selected:
            missing = set(selected) - {row[key] for row in rows}
            if missing:
                raise ValueError(f'Unknown {key}: {sorted(missing)}')
            rows = [r for r in rows if r[key] in selected]
    ready = [r for r in rows if r['status'] == 'ENCODED']
    if not ready or any(r['status'] == 'NOT_RUN' for r in rows):
        raise ValueError('Use a completed export with at least one encoded NLIP instance')
    for row in ready:
        if row['formula'].replace('\\', '/') != row['id'] + '/formula.wcnf':
            raise ValueError('Unexpected formula path for ' + row['id'])
        row['formula'] = row['id'] + '/formula.wcnf'
    for row in rows:
        encoding_details(source, row, tasks[row['id']], export)
    profile = 'pilot' if args.ids or export['profile'] != 'formal' else 'formal'
    default_workers = 2 if profile == 'pilot' else 60
    workers = min(default_workers if args.workers is None else args.workers, len(ready))
    if workers < 1:
        raise ValueError('workers must be positive')
    memory = int(workers * export['memory_gib'] + 10)
    if args.partition == 'bigmem-amd' and (workers > 64 or memory > 1000):
        raise ValueError('Requested workers or memory exceed the bigmem-amd node')
    repo = args.repo.resolve()
    settings = backend(repo, args.solver, args.executable)
    settings['memory_gib'] = export['memory_gib']
    same_pilot = export['profile'] == 'pilot' and repo == Path(export['repo']).resolve()
    plan = dict(profile=profile, source=str(source), repo=str(repo), backend=settings,
                core_commit=export['core_commit'] if same_pilot else revision(repo),
                encoding_commit=export.get('core_commit'),
                partition=args.partition, workers=workers, encoding_workers=export['workers'],
                job_memory_gib=memory,
                seconds=export['seconds'], slot_seconds=export['seconds'] + 400, tasks=rows)
    batch = args.output.resolve() / profile / args.solver / source.name
    batch.mkdir(parents=True, exist_ok=False)
    write_json(batch / 'plan.json', plan)
    if export['profile'] != 'pilot':
        write_submission(batch, plan, args.env_commands, 'goSolver.py')
    print(f'Prepared only: {batch}\n{len(ready)} encoded / {len(rows)} selected, {workers} workers')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='first-stage batch directory')
    parser.add_argument('--repo', type=Path, default=HERE.parent)
    parser.add_argument('--output', type=Path, required=True, help='new results root')
    parser.add_argument('--solver', choices=['WMAXCDCL', 'UWRMAXSAT', 'EVALMAXRES', 'MAXHS'],
                        default='WMAXCDCL')
    parser.add_argument('--executable')
    parser.add_argument('--variants', nargs='+', help='exact variant labels from encoding_results.csv')
    parser.add_argument('--ids', nargs='+', help='select a pilot by exact task IDs')
    parser.add_argument('--workers', type=int)
    parser.add_argument('--partition', default='bigmem-amd')
    parser.add_argument('--env-commands', default='module load python/3.11.7; unset PYTHONHOME UWRFLAGS')
    prepare(parser.parse_args())
