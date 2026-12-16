"""Solve one exported formula within its remaining end-to-end time budget."""
import time
STARTED = time.monotonic()

import argparse
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import threading
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def emit(kind, value):
    print('AIJ_' + kind + ' ' + json.dumps(value), flush=True)


def read_large_formula(path):
    """Read our one-clause-per-line legacy WCNF without int64 or float conversion."""
    from pysat.formula import WCNF
    formula = WCNF()
    with Path(path).open('rb') as source:
        header = next(line.split() for line in source if line.startswith(b'p '))
        formula.nv, count, formula.topw = map(int, header[2:])
        for line in source:
            if not line.strip() or line.startswith(b'c'):
                continue
            weight, *clause, end = map(int, line.split())
            if end != 0:
                raise ValueError('unterminated WCNF clause')
            if weight == formula.topw:
                formula.hard.append(clause)
            else:
                formula.soft.append(clause)
                formula.wght.append(weight)
    if len(formula.hard) + len(formula.soft) != count or sum(formula.wght) + 1 != formula.topw:
        raise ValueError('inconsistent exported WCNF header')
    return formula


def check_answer(request, returncode, timings, original=None, hardening=None):
    """Check DIMACS output, formula cost and the original problem witness."""
    start = time.perf_counter()
    from convert_instances import load_recovery, recover_objective
    from pysat.formula import CNF, WCNF
    from tools.dimacs import read_solver_answer
    from tools.verify import verify_solution
    loaded = time.perf_counter()
    timings['verify_import_seconds'] = loaded - start
    decision = request['task'] == 'decision'
    if original is not None:
        formula = original
    elif request.get('exact_weights'):
        formula = read_large_formula(request['formula'])
    else:
        formula = (CNF if decision else WCNF)(from_file=request['formula'])
    parsed = time.perf_counter()
    timings['formula_read_seconds'] = parsed - loaded
    with Path(request['output'], 'solver.log').open(errors='replace') as source:
        status, model, cost = read_solver_answer(source, returncode, formula, decision=decision,
                                                 hardening=hardening, declared_nv=request.get('declared_variables'))
    checked = time.perf_counter()
    timings['model_check_seconds'] = checked - parsed
    if model is None:
        return dict(status=status, verified=False)
    recovery = load_recovery(Path(request['recovery']))
    objective = None if decision else recover_objective(formula, recovery, cost)
    recovered = time.perf_counter()
    timings['recovery_seconds'] = recovered - checked
    valid, report = verify_solution(recovery['original_problem'], {
        'assignment': model, 'vpool': SimpleNamespace(obj2id=recovery['literal_ids']),
        'name2idx': recovery['name2idx'], 'processed_problem': recovery['processed_problem'],
        'preprocess_meta': recovery['preprocess_meta'],
        'objective_value_exact': str(objective) if status == 'OPTIMAL' else None}, recovery['encoding'])
    timings['original_verify_seconds'] = time.perf_counter() - recovered
    if not valid:
        raise ValueError('original problem verification failed: ' + '; '.join(report['errors']))
    return dict(status=status, verified=True, maxsat_cost=cost,
                objective_exact=None if decision else report['computed_objective_exact'],
                witness=report['var_values'])


def worker(path):
    from convert_instances import attach
    request = json.loads(path.read_text(encoding='utf8'))
    if request.get('cpu') is not None:
        import psutil
        psutil.Process().cpu_affinity([request['cpu']])
    attach(request['repo'])
    stage, returncode = 'solve', None
    timings = {}
    original = hardening = None
    try:
        if request['task'] != 'decision':
            from solver.config import external_weight_issue
            with Path(request['formula']).open('rb') as source:
                header = next(line.split() for line in source if line.startswith(b'p '))
            if header[:2] != [b'p', b'wcnf'] or len(header) != 5:
                raise ValueError('expected exported legacy WCNF with top')
            request['declared_variables'] = int(header[2])
            top = int(header[4])
            request['exact_weights'] = top > 2**53
            issue = external_weight_issue(top, request['solver'])
            if issue and request.get('harden_overflow'):
                emit('PHASE', {'phase': 'hardening', 'at': time.monotonic()})
                from convert_instances import load_recovery
                from solver.solve import prepare_external_formula, _write_wcnf
                original = read_large_formula(request['formula'])
                data = load_recovery(Path(request['recovery']))
                sent, hardening = prepare_external_formula(
                    original, request['solver'], data['encoding'], data['name2idx'], data['literal_ids'])
                top = sent.topw
                issue = external_weight_issue(top, request['solver'])
                if not issue:
                    temporary = Path(request['output']) / 'hardened.wcnf'
                    _write_wcnf(sent, str(temporary))
                    request['command'][-1] = str(temporary)
                    emit('PROGRESS', {'metrics': {'hardening': hardening, 'external_command': request['command']}})
                del sent, data
            if issue:
                emit('RESULT', dict(status='UNSUPPORTED', verified=False,
                                    error=f'{issue}, top={top}', hardening=hardening, solver_returncode=None))
                return
        emit('PHASE', {'phase': 'backend', 'at': time.monotonic()})
        with Path(request['output'], 'solver.log').open('w') as log:
            # Inherit the supervised worker's process group so timeout kills
            # the solver and its descendants together.
            proc = subprocess.run(request['command'], stdout=log, stderr=subprocess.STDOUT)
        returncode = proc.returncode
        emit('PHASE', {'phase': 'verify', 'at': time.monotonic()})
        emit('PROGRESS', {'metrics': {'solver_returncode': returncode}})
        stage = 'verify'
        if returncode not in (0, 10, 20, 30):
            result = dict(status='ERROR', verified=False, error=f'solver exit code {returncode}')
        else:
            result = check_answer(request, returncode, timings, original, hardening)
            if hardening and (result['status'] == 'UNSAT' or
                              (result['status'] == 'OPTIMAL' and result['maxsat_cost'] > hardening['upper'])):
                raise ValueError('result contradicts the feasible hardening bound')
    except Exception as exc:
        result = dict(status='INVALID' if stage == 'verify' else 'ERROR', verified=False, error=str(exc))
    emit('RESULT', {**result, **timings})


def backend(repo, solver, executable=None, command=None):
    """Resolve the configured command once per batch or standalone invocation."""
    from convert_instances import attach
    jobs = attach(repo)
    from internal.experiment import load_config
    config = load_config(jobs / 'config.json')
    metadata = dict(config.get('solver_metadata', {}).get(solver, {}))
    custom_command = command is not None
    if custom_command:
        metadata['seed_policy'] = 'custom command; inspect recorded arguments'
    else:
        executable = executable or os.environ.get('NLIP_' + solver) or config['solver_paths'][solver]
        options = list(config.get('external_solver_args', {}).get(solver, []))
        if solver == 'UWRMAXSAT' and '-m' not in options:
            options = ['-m', '-bm'] + options
        if solver == 'MAXHS':
            options = ['-printSoln', '-printSoln-old-format'] + options
        if solver == 'EVALMAXRES' and '--path_anytime_solver' in options:
            index = options.index('--path_anytime_solver')
            options[index + 1] = os.environ.get('NLIP_EVALMAXRES_HELPER') or str(Path(executable).parent / 'nuwls')
        command = [executable] + options
    return dict(repo=str(repo), solver=solver, command=command,
                verify_seconds=config['profiles']['formal']['verify_seconds'],
                metadata=metadata, custom_command=custom_command)


def solve_one(source, output, stop, *, repo, solver, command, metadata, custom_command,
              cpu=None, started=None, verify_seconds=120, memory_gib=None, model=None):
    """Run one exported task with a fresh clock and the original encoding budget."""
    if started is None:
        started = time.monotonic()
    from convert_instances import write_json
    source = source.resolve()
    folder = source if source.is_dir() else source.parent
    encoded = json.loads((folder / 'result.json').read_text(encoding='utf8'))
    job = json.loads((folder / 'job.json').read_text(encoding='utf8'))
    if (job['task'] == 'decision') != (solver == 'CADICAL'):
        raise ValueError('use CADICAL for decision inputs and a MaxSAT backend for optimization inputs')
    encoding = float(encoded['encode_wall_seconds'])
    budget = float(encoded['budget_seconds'])
    if memory_gib is None:
        memory_gib = encoded.get('memory_budget_gib', 16)
    output.mkdir(parents=True, exist_ok=False)
    request = dict(repo=repo, cpu=cpu, task=job['task'], output=str(output), solver=solver,
                   encoding_result=str(folder / 'result.json'), budget_seconds=budget,
                   encode_wall_seconds=encoding, command=command, solver_metadata=metadata,
                   custom_command=custom_command, harden_overflow=job.get('options', {}).get('harden_overflow', False))
    result = dict(status=encoded['status'], verified=False, solve_wall_seconds=0.0, verify_wall_seconds=0.0)
    setup = 0.0
    remaining = max(0.0, budget - encoding)
    if encoded['status'] == 'ENCODED' and remaining > 0:
        from internal.supervisor import supervise
        formula = folder / Path(encoded['formula'].replace('\\', '/')).name
        recovery = folder / Path(encoded['recovery'].replace('\\', '/')).name
        if source.suffix in ('.cnf', '.wcnf') and source != formula:
            raise ValueError('input formula does not match its encoding record')
        request.update(formula=str(formula), recovery=str(recovery), command=command + [str(formula)])
        write_json(output / 'request.json', request)
        setup = time.monotonic() - started
        remaining = max(0.0, budget - encoding - setup)
        if remaining > 0:
            limits = dict(solve_seconds=remaining, verify_seconds=verify_seconds,
                          memory_gib=memory_gib, poll_seconds=.05)
            try:
                result = supervise([sys.executable, '-u', str(HERE / 'solve_instance.py'),
                                    '--worker', str(output / 'request.json')], output, limits, stop)
            finally:
                # A timeout can kill the worker before it has removed its solver-only copy.
                (output / 'hardened.wcnf').unlink(missing_ok=True)
            result['solve_wall_seconds'] += setup
            if result.get('termination') == 'VERIFY_TIMEOUT':
                result['status'] = 'VERIFY_TIMEOUT'
            elif result['status'] == 'OOM' and result.get('termination_phase') == 'verify':
                result['status'] = 'VERIFY_OOM'
        else:
            result.update(status='TIMEOUT', solve_wall_seconds=setup, termination='BUDGET_EXHAUSTED')
    elif encoded['status'] == 'ENCODED':
        result.update(status='TIMEOUT', termination='BUDGET_EXHAUSTED')
    total = encoding + result['solve_wall_seconds']
    result.update({key: job.get(key) for key in ('id', 'family', 'variant', 'matrix', 'core_commit')})
    result.update(started_monotonic=started, setup_seconds=setup,
                  remaining_after_encoding_seconds=max(0.0, budget - encoding),
                  solve_budget_seconds=remaining,
                  memory_budget_gib=memory_gib, verify_budget_seconds=verify_seconds)
    result.update(solver=solver, cpu=cpu, input=job['input'], task=job['task'], encoding=job['encoding'],
                  encode_wall_seconds=encoding, budget_seconds=budget, encoding_status=encoded['status'],
                  total_wall_seconds=total, external_command=result.get('external_command', request['command']),
                  host=platform.node(), cpu_model=model, python_version=sys.version,
                  solver_metadata=metadata, custom_command=custom_command)
    write_json(output / 'result.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='exported formula, task directory or encoding result.json')
    parser.add_argument('--solver', required=True, choices=['WMAXCDCL', 'MAXHS', 'UWRMAXSAT', 'EVALMAXRES', 'CADICAL'])
    parser.add_argument('--output', type=Path, help='new result directory; default task/solve-SOLVER')
    parser.add_argument('--repo', type=Path, help='override the encoder repository saved in job.json')
    parser.add_argument('--executable', help='override the executable; retain the configured arguments')
    parser.add_argument('--command', nargs=argparse.REMAINDER,
                        help='explicit custom command; overrides the configured executable and arguments')
    args = parser.parse_args()
    if args.command == []:
        parser.error('--command needs an executable')
    if args.command and args.executable:
        parser.error('choose --executable or --command, not both')
    folder = args.input if args.input.is_dir() else args.input.parent
    output = (args.output or folder / ('solve-' + args.solver)).resolve()
    repo = args.repo or os.environ.get('NLIP_REPO')
    if not repo:
        repo = json.loads((folder / 'job.json').read_text(encoding='utf8'))['repo']
    spec = backend(Path(repo).resolve(), args.solver, args.executable, args.command)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    result = solve_one(args.input, output, stop, started=STARTED, **spec)
    encoding = result['encode_wall_seconds']
    total = result['total_wall_seconds']
    status_line = {'OPTIMAL': 'OPTIMUM FOUND', 'FEASIBLE': 'SATISFIABLE',
                   'SAT': 'SATISFIABLE', 'UNSAT': 'UNSATISFIABLE'}.get(result['status'], 'UNKNOWN')
    print('s ' + status_line)
    if result.get('maxsat_cost') is not None:
        print('o ' + str(result['maxsat_cost']))
    if result.get('objective_exact') is not None:
        print('c Original objective : ' + result['objective_exact'])
    print('c Status : ' + result['status'])
    print(f'c Encoding time : {encoding:.6f}s')
    print(f'c Solving time : {result["solve_wall_seconds"]:.6f}s')
    print(f'c Verification time : {result["verify_wall_seconds"]:.6f}s')
    print(f'c Result file : {output / "result.json"}')
    print(f'c Total time : {int(total)}s', flush=True)
    return 1 if result['status'] in ('ERROR', 'INVALID', 'UNSUPPORTED', 'VERIFY_TIMEOUT', 'VERIFY_OOM') else 0


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        worker(Path(sys.argv[2]))
    else:
        raise SystemExit(main())
