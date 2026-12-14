"""Solve one exported formula within its remaining end-to-end time budget."""
import time
STARTED = time.monotonic()

import argparse
from fractions import Fraction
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


def check_answer(request, returncode):
    """Check DIMACS output, formula cost and the original problem witness."""
    from convert_instances import load_recovery
    from pysat.formula import CNF, WCNF
    from tools.verify import verify_solution
    decision = request['task'] == 'decision'
    formula = (CNF if decision else WCNF)(from_file=request['formula'])
    hard = formula.clauses if decision else formula.hard
    status_line, reported_cost, model_lines = '', None, []
    in_model = False
    with Path(request['output'], 'solver.log').open(errors='replace') as source:
        for raw in source:
            line = raw.strip()
            if line.startswith('s '):
                status_line, in_model = line[2:].strip(), False
            elif line.startswith('o '):
                reported_cost, in_model = int(line.split()[1]), False
            elif line.startswith('v '):
                if not in_model:
                    model_lines = []
                model_lines.append(line[2:].strip())
                in_model = True
    declared = {'OPTIMUM FOUND': 'OPTIMAL', 'SATISFIABLE': 'SAT' if decision else 'FEASIBLE',
                'UNSATISFIABLE': 'UNSAT'}.get(status_line)
    exit_status = {10: 'SAT' if decision else 'FEASIBLE', 20: 'UNSAT', 30: 'OPTIMAL'}.get(returncode)
    if declared and exit_status and declared != exit_status:
        raise ValueError('solver status and exit code disagree')
    status = declared or exit_status or 'UNKNOWN'
    if decision and status == 'OPTIMAL':
        raise ValueError('optimization status on a decision input')
    if status in ('UNSAT', 'UNKNOWN'):
        return dict(status=status, verified=False)
    if not model_lines and formula.nv:
        raise ValueError('solver returned no model')
    tokens = ' '.join(model_lines).split()
    if len(tokens) == 1 and len(tokens[0]) == formula.nv and set(tokens[0]) <= {'0', '1'}:
        model = [i if bit == '1' else -i for i, bit in enumerate(tokens[0], 1)]
    else:
        model = [int(t) for t in tokens if t != '0']
    signed = set(model)
    if any(-lit in signed for lit in signed) or any(not any(lit in signed for lit in c) for c in hard):
        raise ValueError('model violates the exported hard formula')
    recovery = load_recovery(Path(request['recovery']))
    objective, cost = None, None
    if not decision:
        cost = sum(w for c, w in zip(formula.soft, formula.wght) if not any(lit in signed for lit in c))
        if reported_cost is not None and reported_cost != cost:
            raise ValueError('reported cost differs from the model cost')
        if sum(formula.wght) != recovery['total_soft_weight']:
            raise ValueError('formula and recovery weights disagree')
        shifted = (sum(formula.wght) - cost - recovery['neg_soft_total']) * recovery['weight_gcd']
        meta = recovery['preprocess_meta'].get('objective', {})
        objective = Fraction(shifted) * Fraction(meta.get('scale_gcd', 1), meta.get('scale_lcm', 1))
        objective += meta.get('constant_shift', 0)
        if meta.get('sense_flip', False):
            objective = -objective
    valid, report = verify_solution(recovery['original_problem'], {
        'assignment': model, 'vpool': SimpleNamespace(obj2id=recovery['literal_ids']),
        'name2idx': recovery['name2idx'], 'processed_problem': recovery['processed_problem'],
        'preprocess_meta': recovery['preprocess_meta'],
        'objective_value_exact': str(objective) if objective is not None else None}, recovery['encoding'])
    if not valid:
        raise ValueError('original problem verification failed: ' + '; '.join(report['errors']))
    return dict(status=status, verified=True, maxsat_cost=cost,
                objective_exact=str(objective) if objective is not None else None,
                witness=report['var_values'])


def worker(path):
    from convert_instances import attach
    request = json.loads(path.read_text())
    attach(request['repo'])
    stage, returncode = 'solve', None
    try:
        with Path(request['output'], 'solver.log').open('w') as log:
            # Inherit the supervised worker's process group so timeout kills
            # the solver and its descendants together.
            proc = subprocess.run(request['command'], stdout=log, stderr=subprocess.STDOUT)
        returncode = proc.returncode
        emit('PHASE', {'phase': 'verify', 'at': time.monotonic()})
        stage = 'verify'
        if returncode not in (0, 10, 20, 30):
            result = dict(status='ERROR', verified=False, error=f'solver exit code {returncode}')
        else:
            result = check_answer(request, returncode)
    except Exception as exc:
        result = dict(status='INVALID' if stage == 'verify' else 'ERROR', verified=False, error=str(exc))
    result['solver_returncode'] = returncode
    emit('RESULT', result)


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
    source = args.input.resolve()
    folder = source if source.is_dir() else source.parent
    encoded = json.loads((folder / 'result.json').read_text())
    job = json.loads((folder / 'job.json').read_text())
    if (job['task'] == 'decision') != (args.solver == 'CADICAL'):
        parser.error('use CADICAL for decision inputs and a MaxSAT backend for optimization inputs')
    encoding = float(encoded['encode_wall_seconds'])
    budget = float(encoded['budget_seconds'])
    output = (args.output or folder / ('solve-' + args.solver)).resolve()
    output.mkdir(parents=True, exist_ok=False)
    repo = str(args.repo or os.environ.get('NLIP_REPO') or job['repo'])
    config = json.loads((Path(repo) / '02_jobs/config.json').read_text())
    metadata = dict(config['solver_metadata'][args.solver])
    custom_command = args.command is not None
    if custom_command:
        metadata['seed_policy'] = 'custom command; inspect recorded arguments'
    else:
        executable = args.executable or os.environ.get('NLIP_' + args.solver) or config['solver_paths'][args.solver]
        options = list(config['external_solver_args'][args.solver])
        if args.solver == 'MAXHS':
            options = ['-printSoln', '-printSoln-old-format'] + options
        if args.solver == 'EVALMAXRES':
            index = options.index('--path_anytime_solver')
            options[index + 1] = os.environ.get('NLIP_EVALMAXRES_HELPER') or str(Path(executable).parent / 'nuwls')
        args.command = [executable] + options
    from convert_instances import attach, write_json
    attach(repo)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    request = dict(repo=repo, task=job['task'], output=str(output), solver=args.solver,
                   encoding_result=str(folder / 'result.json'), budget_seconds=budget,
                   encode_wall_seconds=encoding, command=args.command, solver_metadata=metadata,
                   custom_command=custom_command)
    result = dict(status=encoded['status'], verified=False, solve_wall_seconds=0.0, verify_wall_seconds=0.0)
    remaining = max(0.0, budget - encoding)
    issue = None
    if encoded['status'] == 'ENCODED' and job['task'] == 'optimization':
        # Read the actual legacy header, including exports from older batches.
        from solver.config import external_weight_issue
        with (folder / Path(encoded['formula']).name).open() as stream:
            header = next(line for line in stream if line.startswith('p wcnf '))
        issue = external_weight_issue(int(header.split()[4]), args.solver)
    if issue:
        result.update(status='UNSUPPORTED', error=issue)
    elif encoded['status'] == 'ENCODED' and remaining > 0:
        from internal.supervisor import supervise
        formula = folder / Path(encoded['formula']).name
        recovery = folder / Path(encoded['recovery']).name
        if source.suffix in ('.cnf', '.wcnf') and source != formula:
            parser.error('input formula does not match its encoding record')
        request.update(formula=str(formula), recovery=str(recovery), command=args.command + [str(formula)])
        write_json(output / 'request.json', request)
        setup = time.monotonic() - STARTED
        remaining = max(0.0, budget - encoding - setup)
        if remaining > 0:
            limits = dict(solve_seconds=remaining, verify_seconds=120, outer_seconds=remaining + 120,
                          memory_gib=encoded.get('memory_budget_gib', 16), poll_seconds=.05)
            result = supervise([sys.executable, '-u', str(HERE / 'solve_instance.py'),
                                '--worker', str(output / 'request.json')], output, limits, stop)
            result['solve_wall_seconds'] += setup
            if result['status'] == 'OUTER_TIMEOUT':
                result['status'] = 'TIMEOUT'
        else:
            result.update(status='TIMEOUT', solve_wall_seconds=setup, termination='BUDGET_EXHAUSTED')
    elif encoded['status'] == 'ENCODED':
        result.update(status='TIMEOUT', termination='BUDGET_EXHAUSTED')
    total = encoding + result['solve_wall_seconds']
    result.update(solver=args.solver, input=job['input'], task=job['task'], encoding=job['encoding'],
                  encode_wall_seconds=encoding, budget_seconds=budget, encoding_status=encoded['status'],
                  total_wall_seconds=total, external_command=request['command'],
                  host=platform.node(), python_version=sys.version,
                  solver_metadata=metadata, custom_command=custom_command)
    write_json(output / 'result.json', result)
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
    return 1 if result['status'] in ('ERROR', 'INVALID') else 0


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        worker(Path(sys.argv[2]))
    else:
        raise SystemExit(main())
