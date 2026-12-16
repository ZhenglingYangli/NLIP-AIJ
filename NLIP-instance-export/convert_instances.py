"""Export formulas with the NLIP-AIJ encoder; optionally check AES reference assignments."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import pickle
import platform
from queue import Queue
import shlex
import signal
import subprocess
import sys
import threading
import time
import traceback

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def write_json(path, value):
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def attach(repo):
    root = Path(repo).resolve()
    if (root / '01_codes').is_dir():
        code, jobs = root / '01_codes', root / '02_jobs'
    else:
        code, jobs = root / 'codes', root / 'jobs'
        sys.path.insert(0, str(code / 'codes'))
    sys.path[:0] = [str(code), str(jobs)]
    return jobs


def revision(repo):
    """Resolve the version at preparation time, before the compute worker runs."""
    repo = Path(repo)
    if (repo / '.git').exists():
        return subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
    if (repo / 'REVISION').is_file():
        return (repo / 'REVISION').read_text(encoding='ascii').strip()


def load_recovery(path):
    """Load this tool's trusted recovery file, including original SMT assertions."""
    with Path(path).open('rb') as source:
        recovery = pickle.load(source)
    problem = recovery['original_problem']
    if '_smt2_text' in problem:
        import z3
        problem['_smt_assertions'] = z3.parse_smt2_string(problem.pop('_smt2_text'))
    return recovery


def recover_objective(formula, recovery, cost):
    """Use the same cost map as the integrated solver on the original WCNF."""
    from tools.arithmetic import cost_recovery
    if sum(formula.wght) != recovery['total_soft_weight']:
        raise ValueError('formula and recovery weights disagree')
    formula._preprocess_meta = recovery['preprocess_meta']
    formula._weight_gcd = recovery['weight_gcd']
    formula._neg_soft_total = recovery['neg_soft_total']
    alpha, beta = cost_recovery(formula)
    return alpha * cost + beta


ENCODINGS = ('oh', 'una', 'bin', 'bin-d')


def variants(method, matrix, encodings):
    """Keep the frozen BIN+D identifier; change only the selected representation."""
    options = method.get('options', {})
    if matrix not in ('optimized', 'control', 'paired'):
        name = method['encoding'].lower()
        if options.get('use_decomposition'):
            name += '-d' if options.get('decomp_shared', True) else '-d-unshared'
        yield name, method['encoding'], options
        return
    if not options.get('excess_cost'):
        raise ValueError('optimized requires the matching NLIPSat core and job generator')
    for name in encodings or (('bin-d',) if matrix == 'optimized' else ENCODINGS):
        encoding = name.split('-')[0].upper()
        opts = dict(options, encoding=encoding, use_decomposition=name == 'bin-d')
        if matrix != 'optimized':
            yield 'control-' + name, encoding, dict(opts, project_bounds=False,
                                                   interval_rows=False, excess_cost=False)
        if matrix != 'control':
            yield 'optimized' if name == 'bin-d' else 'optimized-' + name, encoding, opts


def prepare(a):
    if a.profile == 'pilot' and not a.families:
        raise ValueError('Select the pilot families explicitly')
    if a.profile == 'aes-check' and a.matrix in ('optimized', 'control', 'paired'):
        raise ValueError('aes-check uses the original four encodings, not the optimized matrix')
    if a.encodings and a.matrix not in ('optimized', 'control', 'paired'):
        raise ValueError('--encodings requires --matrix optimized, control or paired')
    jobs = attach(a.repo)
    from internal.experiment import load_config, make_jobs
    config = load_config(jobs / 'config.json')
    if a.profile == 'aes-check' and 'aes' not in config['families']:
        raise ValueError('aes-check requires a repository with the AES family configured')
    config['benchmark_root'] = str(a.benchmark.resolve())
    config['families']['diverse']['input_root'] = str(a.diverse.resolve())
    config['families']['mipo']['input_root'] = str(a.mipo.resolve())
    matrices = ['main'] if a.profile == 'aes-check' else (['main', 'decomposition'] if a.matrix == 'all' else [a.matrix])
    families = ['aes'] if a.profile == 'aes-check' else (a.families or list(config['families']))
    if a.pilot_inputs:
        if a.profile != 'pilot':
            raise ValueError('--pilot-inputs requires --profile pilot')
        selected = a.pilot_inputs.read_text(encoding='utf8').split()
        if not selected or len(set(selected)) != len(selected):
            raise ValueError('Empty or duplicate pilot inputs')
    tasks = {}
    for matrix in matrices:
        source_matrix = 'optimized' if matrix in ('paired', 'control') else matrix
        for job in make_jobs(config, 'smoke' if a.profile == 'smoke' else 'formal', source_matrix, families):
            method = job['method']
            if 'encoding' not in method:
                continue  # Direct baselines do not consume exported formulas.
            if a.pilot_inputs and Path(job['input']).name not in selected:
                continue
            for variant, encoding, options in variants(method, matrix, a.encodings):
                identifier = '/'.join([job['family'], variant, Path(job['input']).stem])
                task = dict(id=identifier, family=job['family'], input=job['input'],
                            task=job['task'], encoding=encoding, options=options,
                            variant=variant, k=job.get('k'), matrix=matrix)
                if identifier in tasks and tasks[identifier] != task:
                    raise ValueError('inconsistent shared encoding: ' + identifier)
                tasks[identifier] = task
    if a.pilot_inputs and {Path(t['input']).name for t in tasks.values()} != set(selected):
        raise ValueError('Pilot inputs must be in the selected family manifests')
    ordered = list(tasks.values())
    if a.pilot_inputs:
        # Keep each four-encoding block together in the fixed cross-family order.
        position = {name: i for i, name in enumerate(selected)}
        ordered.sort(key=lambda task: position[Path(task['input']).name])
    if not tasks or min(a.seconds, a.memory_gib, a.workers) <= 0:
        raise ValueError('nonempty task list and positive budgets/workers required')
    if a.job_memory_gib < a.workers * a.memory_gib + 1:
        raise ValueError('job memory must cover all workers plus at least 1 GiB for the runner')
    batch = a.output.resolve()
    batch.mkdir(parents=True, exist_ok=False)
    plan = dict(repo=str(a.repo.resolve()), python=sys.executable, profile=a.profile,
                matrix='main' if a.profile == 'aes-check' else a.matrix, seconds=a.seconds, memory_gib=a.memory_gib,
                workers=a.workers, partition=a.partition, job_memory_gib=a.job_memory_gib,
                tasks=ordered, created=datetime.now().isoformat(),
                core_commit=revision(a.repo))
    write_json(batch / 'plan.json', plan)
    if a.profile == 'pilot':
        print(f'Prepared {len(tasks)} pilot tasks in {batch}')
        return  # Run inside the calibration allocation, without changing submit_all.sh.
    write_submission(batch, plan, a.env_commands)
    (HERE / 'submit_all.sh').write_text('#!/usr/bin/env bash\nexec bash ' + shlex.quote(str(batch / 'submit.sh')) + '\n')
    print(json.dumps({'profile':a.profile, 'matrix':a.matrix, 'formulas':len(tasks),
                     'by_family':dict(Counter(t['family'] for t in tasks.values())), 'batch':str(batch)}, indent=2))
    print('Prepared only. Submit with: bash submit_all.sh')


def write_submission(batch, plan, env_commands, entry='convert_instances.py'):
    """Prepare a single-node Slurm command without submitting it."""
    workers = plan['workers']
    count = sum(row.get('status', 'ENCODED') == 'ENCODED' for row in plan['tasks'])
    waves = (count + workers - 1) // workers
    hours = int(waves * plan.get('slot_seconds', plan['seconds']) // 3600) + 2
    if plan['partition'] == 'bigmem-amd' and hours > 240:
        raise ValueError('batch exceeds the configured 240-hour bigmem-amd limit; increase workers or split the matrix')
    command = ['sbatch', '--parsable', '--export=ALL', '--nodes=1', '--ntasks=1', '--hint=nomultithread',
               '--exclusive', '--partition=' + plan['partition'], '--cpus-per-task=' + str(workers),
               '--mem=' + str(plan['job_memory_gib']) + 'G', '--time=' + f'{hours // 24}-{hours % 24:02d}:00:00',
               '--signal=B:TERM@60', '--output=' + str(batch / 'slurm-%j.log'),
               str(HERE / 'jobslurm.sh'), str(batch), entry]
    revision_check = []
    if plan['core_commit']:
        repo = shlex.quote(plan['repo'])
        current = f'git -C {repo} rev-parse HEAD' if (Path(plan['repo']) / '.git').exists() else f'cat {repo}/REVISION'
        revision_check = [f'[[ $({current}) == {shlex.quote(plan["core_commit"])} ]]'
                          ' || { echo "Encoder revision changed. Prepare a new plan." >&2; exit 1; }']
    script = '\n'.join(['#!/usr/bin/env bash', 'set -euo pipefail',
        'export EXPORT_ROOT=' + shlex.quote(str(HERE)),
        'export EXPORT_PYTHON=' + shlex.quote(sys.executable),
        'export ENV_COMMANDS=' + shlex.quote(env_commands),
        'if [[ -n $ENV_COMMANDS ]]; then eval "$ENV_COMMANDS"; fi',
        '[[ ! -f ' + shlex.quote(str(batch / 'job_id.txt')) + ' ]] || { echo "Batch already submitted" >&2; exit 1; }',
        *revision_check,
        'job_id=$(' + shlex.join(command) + ')',
        'printf "%s\\n" "$job_id" > ' + shlex.quote(str(batch / 'job_id.txt')),
        'echo "Submitted $job_id"', ''])
    (batch / 'submit.sh').write_text(script, encoding='utf-8', newline='\n')


def worker(path):
    job = json.loads(path.read_text(encoding='utf8'))
    attach(job['repo'])
    import psutil
    psutil.Process().cpu_affinity([job['cpu']])
    from telemetry import enable, progress
    from nlipsat import load_problem
    from solver.config import EncodingConfig, external_weight_issue
    from solver.solve import build_wcnf, _write_wcnf
    enable()
    progress('parse')
    if job['task'] == 'decision':
        from tools.smt2_parser import parse_smt2_file
        problem = parse_smt2_file(job['input'], objective_mode='zero')
    else:
        problem = load_problem(job['input'], k=job.get('k'))
    progress('encode')
    cfg = EncodingConfig(**job['options'])
    cfg.encoding_deadline = job['deadline']
    cfg.workdir = str(path.parent)
    formula, names, timings, pool = build_wcnf(problem, job['encoding'], cfg, collect_timings=True)
    progress('write')
    filename = 'formula.cnf' if job['task'] == 'decision' else 'formula.wcnf'
    temporary = path.parent / (filename + '.tmp')
    if job['task'] == 'decision':
        if formula.soft:
            raise ValueError('decision encoding has soft clauses')
        # Use the same writer as the original CaDiCaL interface, including
        # variable-count headers and empty-clause formatting.
        from pysat.formula import CNF
        CNF(from_clauses=formula.hard, by_ref=True).to_file(str(temporary))
    else:
        _write_wcnf(formula, str(temporary))
    # Save only recovery data, without a second copy of the CNF clauses.
    original = dict(problem)
    processed = dict(formula._processed_problem)
    if '_smt_assertions' in original:
        import z3
        source = z3.Solver()
        source.add(original.pop('_smt_assertions'))
        original['_smt2_text'] = source.to_smt2()
        processed.pop('_smt_assertions', None)
    recovery = dict(original_problem=original, processed_problem=processed,
                    preprocess_meta=formula._preprocess_meta, name2idx=names,
                    literal_ids=dict(pool.obj2id), encoding=job['encoding'],
                    total_soft_weight=sum(formula.wght), weight_gcd=formula._weight_gcd,
                    neg_soft_total=getattr(formula, '_neg_soft_total', 0))
    with (path.parent / 'recovery.pkl.tmp').open('wb') as out:
        pickle.dump(recovery, out, protocol=pickle.HIGHEST_PROTOCOL)
    temporary.replace(path.parent / filename)
    (path.parent / 'recovery.pkl.tmp').replace(path.parent / 'recovery.pkl')
    blocked = {s: why for s in ('MAXHS', 'WMAXCDCL', 'UWRMAXSAT', 'EVALMAXRES')
               if (why := external_weight_issue(formula.topw, s))}
    result = dict(status='ENCODED', formula=filename, recovery='recovery.pkl',
                  top_weight=formula.topw if job['task'] == 'optimization' else None,
                  unsupported_backends={} if cfg.harden_overflow else blocked,
                  hardening_candidates=list(blocked) if cfg.harden_overflow else [],
                  variables=formula.nv, hard=len(formula.hard), soft=len(formula.soft),
                  bytes=(path.parent / filename).stat().st_size,
                  encoding_stats=formula._encoding_stats, timings=timings)
    print('AIJ_RESULT ' + json.dumps(result), flush=True)


def summarize(batch):
    plan = json.loads((batch / 'plan.json').read_text(encoding='utf8'))
    fields = ['id','family','variant','input','status','encode_wall_seconds','budget_seconds',
              'peak_tree_rss_bytes','host','cpu','formula','recovery','variables','hard','soft','bytes',
              'top_weight','unsupported_backends','hardening_candidates','error']
    statuses = Counter()
    with (batch / 'encoding_results.csv').open('w', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        for task in plan['tasks']:
            path = batch / task['id'] / 'result.json'
            result = json.loads(path.read_text(encoding='utf8')) if path.exists() else {'status':'NOT_RUN'}
            row = {**task, **result}
            for key in ('unsupported_backends', 'hardening_candidates'):
                if key in row:
                    row[key] = json.dumps(row[key])
            writer.writerow(row)
            statuses[result['status']] += 1
    summary = dict(profile=plan['profile'], planned=len(plan['tasks']), statuses=dict(statuses))
    write_json(batch / 'summary.json', summary)
    print(json.dumps(summary, indent=2), flush=True)
    return summary


def run_parallel(plan, operation):
    """Give each active task a distinct CPU and forward termination to its supervisor."""
    from internal.runner import available_cpus
    cpus = available_cpus()
    if plan['workers'] > len(cpus):
        raise ValueError('worker count exceeds allocated physical cores')
    for variable in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
        os.environ[variable] = '1'
    slots = Queue()
    for cpu in cpus[:plan['workers']]:
        slots.put(cpu)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    def dispatch(task):
        if stop.is_set():
            return
        cpu = slots.get()
        try:
            operation(task, cpu, stop)
        finally:
            slots.put(cpu)

    with ThreadPoolExecutor(max_workers=plan['workers']) as pool:
        for _ in pool.map(dispatch, plan['tasks']):
            pass


def cpu_model():
    cpuinfo = Path('/proc/cpuinfo')
    if not cpuinfo.exists():
        return [platform.processor()]
    return sorted({line.split(':', 1)[1].strip() for line in cpuinfo.read_text().splitlines()
                   if line.startswith('model name')})


def run(batch):
    plan = json.loads((batch / 'plan.json').read_text(encoding='utf8'))
    attach(plan['repo'])
    from internal.supervisor import supervise
    models = cpu_model()
    if any((batch / task['id'] / 'result.json').exists() for task in plan['tasks']):
        raise ValueError('this batch already has results; prepare a new batch for another run')
    limits = dict(solve_seconds=plan['seconds'], verify_seconds=0,
                  outer_seconds=plan['seconds'], memory_gib=plan['memory_gib'], poll_seconds=.05)

    def one(task, cpu, stop):
        folder = batch / task['id']
        folder.mkdir(parents=True, exist_ok=True)
        job = dict(task, repo=plan['repo'], core_commit=plan.get('core_commit'),
                   cpu=cpu, deadline=time.time()+plan['seconds'])
        write_json(folder / 'job.json', job)
        result = supervise([plan['python'], '-u', str(HERE / 'convert_instances.py'),
                            'worker', str(folder / 'job.json')], folder, limits, stop)
        if result['status'] == 'OUTER_TIMEOUT':
            result['status'] = 'TIMEOUT'
        result['encode_wall_seconds'] = result['wall_seconds']
        result['budget_seconds'] = plan['seconds']
        result.update(host=platform.node(), cpu=cpu, cpu_model=models, python_version=sys.version)
        if result['status'] != 'ENCODED':
            for name in ['formula.cnf','formula.wcnf','recovery.pkl','formula.cnf.tmp','formula.wcnf.tmp','recovery.pkl.tmp']:
                (folder / name).unlink(missing_ok=True)
            result.update(formula=None, recovery=None)
        else:
            result['formula'] = str(Path(task['id']) / result['formula'])
            result['recovery'] = str(Path(task['id']) / result['recovery'])
        write_json(folder / 'result.json', result)
        print(task['id'], result['status'], round(result['encode_wall_seconds'], 4), flush=True)

    run_parallel(plan, one)
    summary = summarize(batch)
    if plan['profile'] == 'aes-check':
        from check_aes import check_batch
        check_batch(batch)
    if plan['profile'] == 'smoke' and summary['statuses'] != {'ENCODED':len(plan['tasks'])}:
        raise SystemExit('Small conversion check failed; inspect summary.json and instance logs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('prepare')
    for key in ['repo','benchmark','diverse','mipo','output']:
        p.add_argument('--'+key, type=Path, required=True)
    p.add_argument('--profile', choices=['smoke','pilot','formal','aes-check'], default='smoke')
    p.add_argument('--families', nargs='+', help='only these configured families; default all')
    p.add_argument('--pilot-inputs', type=Path, help='fixed input filenames from the selected manifests')
    p.add_argument('--matrix', choices=['main','decomposition','all','optimized','control','paired'], default='all')
    p.add_argument('--encodings', nargs='+', choices=ENCODINGS)
    p.add_argument('--seconds', type=float, default=3600)
    p.add_argument('--memory-gib', type=float, default=16)
    p.add_argument('--workers', type=int, default=60)
    p.add_argument('--job-memory-gib', type=int, default=970)
    p.add_argument('--partition', default='bigmem-amd')
    p.add_argument('--env-commands', default='')
    for name in ['run','summarize','worker']:
        sub.add_parser(name).add_argument('path', type=Path)
    a = parser.parse_args()
    if a.action == 'prepare':
        prepare(a)
    elif a.action == 'run':
        run(a.path.resolve())
    elif a.action == 'summarize':
        summarize(a.path.resolve())
    else:
        try:
            worker(a.path.resolve())
        except Exception as exc:
            traceback.print_exc()
            status = 'TIMEOUT' if isinstance(exc, TimeoutError) else 'ERROR'
            print('AIJ_RESULT ' + json.dumps({'status':status, 'error':str(exc)}), flush=True)


if __name__ == '__main__':
    main()
