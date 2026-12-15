import os
import pickle
import sys
from inspect import signature
import subprocess
import tempfile
import time
from math import ceil, gcd
from fractions import Fraction
from functools import reduce
from pysat.formula import WCNF, IDPool
from pysat.examples.rc2 import RC2
from pysat.solvers import Solver
from encoders.indicators import EncodingTimeoutError
from encoders.encoder_driver import add_domain_constraints, encode_constraints, encode_excess, encode_objective
from .config import EncodingConfig as EncodingConfig  # public compatibility import
from .config import external_weight_issue
from tools.preprocessing import preprocess_problem
from tools.arithmetic import cost_recovery
from tools.verify import verify_solution


def _preprocess_wcnf(wcnf):
    if not wcnf.hard:
        return

    orig_hard = len(wcnf.hard)

    # Compact in place and only rebuild clauses shortened by a unit.
    units = {c[0] for c in wcnf.hard if len(c) == 1}
    if units:
        keep = 0
        for clause in wcnf.hard:
            if len(clause) > 1:
                if any(lit in units for lit in clause):
                    continue
                if any(-lit in units for lit in clause):
                    clause = [lit for lit in clause if -lit not in units]
            wcnf.hard[keep] = clause
            keep += 1
        del wcnf.hard[keep:]

    # Search only shorter clauses containing an indexed literal. Retaining
    # unchecked clauses when the comparison budget expires is equivalent.
    if len(wcnf.hard) < 50_000:
        by_length = {}
        unique = sorted({frozenset(c) for c in wcnf.hard}, key=lambda c: (len(c), tuple(sorted(c))))
        remaining = 4 * sum(len(c) for c in unique)
        retained = []
        for cs in unique:
            if not cs:
                retained = [[]]
                break
            subsumed = False
            for length in range(1, min(3, len(cs) - 1) + 1):
                index = by_length.get(length, {})
                for lit in sorted(cs):
                    for candidate in index.get(lit, ()):
                        if remaining <= 0:
                            break
                        remaining -= 1
                        if candidate.issubset(cs):
                            subsumed = True
                            break
                    if subsumed or remaining <= 0:
                        break
                if subsumed or remaining <= 0:
                    break
            if subsumed:
                continue
            retained.append(sorted(cs))
            if len(cs) <= 3:
                by_length.setdefault(len(cs), {}).setdefault(min(cs), []).append(cs)
        wcnf.hard = retained

    removed = orig_hard - len(wcnf.hard)
    if removed > 0:
        print(f"  [wcnf-preprocess] removed {removed} hard clauses "
              f"(units: {len(units)}, subsumption applied)")


def _check_encoding_deadline(cfg, phase_name=""):
    deadline = getattr(cfg, 'encoding_deadline', 0.0)
    if deadline > 0 and time.time() > deadline:
        raise EncodingTimeoutError(
            f"Encoding deadline exceeded during {phase_name}")


def _formula_counts(wcnf):
    return {'variables': wcnf.nv, 'hard': len(wcnf.hard), 'soft': len(wcnf.soft),
            'max_weight_bits': max(wcnf.wght, default=0).bit_length(),
            'total_weight_bits': sum(wcnf.wght).bit_length()}


def build_wcnf(problem, encoding, cfg, collect_timings=False):
    timings = {} if collect_timings else None

    stats = problem.get('_parse_stats', {})
    if stats.get('skipped') or stats.get('defaulted_bounds'):
        raise ValueError('cannot encode an incomplete or artificially bounded SMT translation')

    # 0. Preprocessing
    t0 = time.time()
    if problem.get('objective', {}).get('factor_blocks'):
        raise ValueError('the experiment package requires an explicit polynomial objective')
    processed_problem, preprocess_meta = preprocess_problem(
        problem, scale_limit=cfg.preprocess_scale_limit,
        enable_integerize=cfg.preprocess_integerize,
        enable_optimizations=cfg.enable_preprocess, project_bounds=cfg.project_bounds)
    problem = processed_problem
    if collect_timings:
        timings['preprocess'] = time.time() - t0
    _check_encoding_deadline(cfg, "preprocessing")

    vpool = IDPool()
    wcnf = WCNF()

    var_names = sorted(problem.get('variables', {}).keys())
    name2idx = {name: i + 1 for i, name in enumerate(var_names)}

    # Global AND-gate cache shared across constraints and objective (BIN encoding)
    if encoding == 'BIN':
        cfg._global_and_cache = {}

    # 1. Domain constraints
    t1 = time.time()
    add_domain_constraints(problem, encoding, name2idx, vpool, wcnf, cfg)
    if collect_timings:
        timings['domain_constraints'] = time.time() - t1
    _check_encoding_deadline(cfg, "domain constraints")

    # 2. Problem constraints
    t2 = time.time()
    excess, fixed_cost = [], 0
    if cfg.excess_cost:
        problem, excess, fixed_cost = encode_excess(problem, encoding, name2idx, vpool, wcnf)
        meta = preprocess_meta['objective']
        meta['constant_shift'] -= fixed_cost / meta['scale']
    cutoff = None
    incumbent = preprocess_meta.get('projection', {}).get('incumbent')
    if cfg.interval_rows and incumbent is not None:
        meta = preprocess_meta['objective']
        target = Fraction(incumbent) * (-1 if meta['sense_flip'] else 1)
        cutoff = ceil((target - meta['constant_shift']) * meta['scale'])
    wcnf_cons = encode_constraints(problem, encoding, name2idx, vpool, cfg, cutoff)
    wcnf.hard.extend(wcnf_cons.hard)
    wcnf_cons.hard = []
    wcnf.nv = max(wcnf.nv, wcnf_cons.nv)
    if collect_timings:
        timings['problem_constraints'] = time.time() - t2
    _check_encoding_deadline(cfg, "problem constraints")

    # 3. Objective function
    t3 = time.time()
    wcnf_obj = encode_objective(problem, encoding, name2idx, vpool, cfg)
    for bit, price in excess:
        wcnf_obj.append([-bit], weight=price)
    if excess:
        wcnf_obj._neg_soft_total = getattr(wcnf_obj, '_neg_soft_total', 0) + sum(w for _, w in excess)
    wcnf.hard.extend(wcnf_obj.hard)
    wcnf_obj.hard = []
    wcnf.soft, wcnf.wght = wcnf_obj.soft, wcnf_obj.wght
    wcnf.nv = max(wcnf.nv, wcnf_obj.nv)
    _obj_elapsed = time.time() - t3
    if collect_timings:
        timings['objective_encoding'] = _obj_elapsed
    _check_encoding_deadline(cfg, "objective encoding")

    empty_stats = {'decomposed_terms': 0, 'multiplication_requests': 0,
                   'multiplication_nodes': 0, 'cache_hits': 0}
    objective_stats = {**empty_stats, **getattr(wcnf_obj, '_decomposition_stats', {})}
    constraint_stats = {**empty_stats, **getattr(wcnf_cons, '_decomposition_stats', {})}
    wcnf._encoding_stats = {
        'objective_binary_fastpath': getattr(wcnf_obj, '_binary_fastpath', False),
        'decomposition_requested': encoding == 'BIN' and cfg.use_decomposition,
        'decomposition_effective': objective_stats['decomposed_terms'] + constraint_stats['decomposed_terms'] > 0,
        'decomp_strategy': cfg.decomp_strategy, 'decomp_shared': cfg.decomp_shared,
        'decomp_exact': cfg.decomp_exact, 'objective': objective_stats,
        'constraints': constraint_stats, 'generated': _formula_counts(wcnf)}

    if 'projection' in preprocess_meta:
        wcnf._encoding_stats['projection'] = preprocess_meta['projection']
    if fixed_cost:
        wcnf._encoding_stats['excess'] = dict(fixed_cost=fixed_cost, bits=len(excess))

    if encoding == 'BIN' and hasattr(cfg, '_global_and_cache'):
        cache_size = sum(len(v) if k == '_lin_prod_cache' else 1
                         for k, v in cfg._global_and_cache.items())
        if cache_size > 0:
            print(f"  [global-cache] shared AND-gate cache: {cache_size} gates")
        del cfg._global_and_cache

    # Record negative-weight offset
    if hasattr(wcnf_obj, '_neg_soft_total'):
        wcnf._neg_soft_total = getattr(wcnf_obj, '_neg_soft_total', 0)

    # Soft weight GCD normalization (Direction 1/5: core-friendly)
    weight_gcd = 1
    if getattr(cfg, 'weight_gcd_normalize', True) and wcnf.wght:
        weight_gcd = reduce(gcd, wcnf.wght)
        if weight_gcd > 1:
            wcnf.wght = [w // weight_gcd for w in wcnf.wght]
            if hasattr(wcnf, '_neg_soft_total'):
                wcnf._neg_soft_total = wcnf._neg_soft_total // weight_gcd
            print(f"  [weight-norm] GCD={weight_gcd}, weights reduced {weight_gcd}x")
    wcnf._weight_gcd = weight_gcd

    # WCNF-level preprocessing: unit propagation and subsumption
    _preprocess_wcnf(wcnf)

    wcnf.topw = sum(wcnf.wght) + 1
    wcnf._encoding_stats['simplified'] = _formula_counts(wcnf)
    wcnf._encoding_stats['weight_gcd'] = weight_gcd

    print(f"  Vars: {wcnf.nv}, Hard: {len(wcnf.hard)}, Soft: {len(wcnf.soft)}, Top: {wcnf.topw}")

    # Attach preprocessing metadata and processed problem
    wcnf._preprocess_meta = preprocess_meta
    wcnf._vpool = vpool
    wcnf._processed_problem = processed_problem

    if collect_timings:
        timings['build_total'] = time.time() - t0
        return wcnf, name2idx, timings, vpool
    return wcnf, name2idx, vpool


def solve_rc2(wcnf, phases=None):
    try:
        with RC2(wcnf, solver='glucose42', adapt=True, exhaust=True, trim=3) as solver:
            if phases:
                solver.oracle.set_phases(phases)
            solution = solver.compute()
            return (-1, []) if solution is None else (solver.cost, solution)
    except Exception as e:
        # PySAT can get an empty assumption core while trimming an infeasible
        # hard part. Confirm infeasibility independently before returning UNSAT.
        if isinstance(e, TypeError):
            with Solver(bootstrap_with=wcnf.hard) as check:
                if not check.solve():
                    return -1, []
        raise RuntimeError(f"RC2 failed: {e}") from e


def _timed_rc2(wcnf, deadline):
    """Isolate the native solver so the caller can stop it on Windows too."""
    formula = WCNF()
    formula.nv, formula.hard = wcnf.nv, wcnf.hard
    formula.soft, formula.wght, formula.topw = wcnf.soft, wcnf.wght, wcnf.topw
    payload = pickle.dumps(formula, protocol=pickle.HIGHEST_PROTOCOL)
    remaining = deadline - time.time()
    if remaining <= 0:
        return -1, None
    command = """import pickle, sys
sys.path.insert(0, sys.argv[1])
from solver.solve import solve_rc2
pickle.dump(solve_rc2(pickle.load(sys.stdin.buffer)), sys.stdout.buffer)
"""
    try:
        proc = subprocess.run([sys.executable, '-c', command, os.path.dirname(os.path.dirname(__file__))],
                              input=payload, capture_output=True, timeout=remaining, check=True)
    except subprocess.TimeoutExpired:
        return -1, None
    return pickle.loads(proc.stdout)


def _write_wcnf(wcnf, path):
    """Write classic WCNF using either generation of the PySAT API."""
    options = {'format': 'legacy'} if 'format' in signature(wcnf.to_file).parameters else {}
    wcnf.to_file(path, **options)


def prepare_external_formula(wcnf, backend, encoding, names, literal_ids):
    """Keep the original cost map. Only harden when this backend needs it."""
    if not external_weight_issue(wcnf.topw, backend):
        return wcnf, None
    lower = [literal_ids[f'x_{q}@0'] for q in names.values()] if encoding == 'OH' else []
    return _harden_overflow(wcnf, lower)


def _harden_overflow(wcnf, assumptions=()):
    """A feasible cost U excludes violations of weights > U from every optimum."""
    with Solver(name='m22', bootstrap_with=wcnf.hard) as sat:
        sat.conf_budget(10_000)
        # Try the lower endpoints for OH, then drop the assumptions if infeasible.
        feasible = sat.solve_limited(assumptions=list(assumptions))
        if feasible is False and assumptions:
            feasible = sat.solve_limited()
        if not feasible:
            return wcnf, None
        positive = {lit for lit in sat.get_model() if lit > 0}
    # Complete variables absent from the hard formula with false.
    upper = sum(weight for clause, weight in zip(wcnf.soft, wcnf.wght)
                if not any((abs(lit) in positive) == (lit > 0) for lit in clause))
    reduced = WCNF()
    reduced.nv, reduced.hard = wcnf.nv, wcnf.hard.copy()
    for clause, weight in zip(wcnf.soft, wcnf.wght):
        if weight > upper:
            reduced.hard.append(clause)
        else:
            reduced.soft.append(clause)
            reduced.wght.append(weight)
    reduced.topw = sum(reduced.wght) + 1
    return reduced, dict(upper=upper, hardened=len(wcnf.soft) - len(reduced.soft), top=reduced.topw)


def read_solver_answer(lines, returncode, formula, *, decision=False, hardening=None, declared_nv=None):
    """Read DIMACS status and check the model against the supplied CNF or WCNF."""
    hard = formula.clauses if decision else formula.hard
    status_line, reported_cost, model_lines = '', None, []
    in_model = False
    for raw in lines:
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
                'UNSATISFIABLE': 'UNSAT'}.get(status_line, 'UNKNOWN' if status_line else None)
    exit_status = {10: 'SAT' if decision else 'FEASIBLE', 20: 'UNSAT', 30: 'OPTIMAL'}.get(returncode)
    if declared and exit_status and declared != exit_status:
        raise ValueError('solver status and exit code disagree')
    status = declared or exit_status or 'UNKNOWN'
    if decision and status == 'OPTIMAL':
        raise ValueError('optimization status on a decision input')
    if status == 'UNKNOWN' and model_lines and not decision:
        status = 'FEASIBLE'  # Keep an incumbent only after checking it below.
    if status in ('UNSAT', 'UNKNOWN'):
        return status, None, None
    if declared_nv is None:
        declared_nv = formula.nv
    if not model_lines and declared_nv:
        raise ValueError('solver returned no model')
    tokens = ' '.join(model_lines).split()
    if not decision and len(tokens) == 1 and set(tokens[0]) <= {'0', '1'}:
        model = [i if bit == '1' else -i for i, bit in enumerate(tokens[0], 1)]
    else:
        model = [int(token) for token in tokens if token != '0']
    signed = set(model)
    if any(-lit in signed or abs(lit) > declared_nv for lit in signed) or any(not any(lit in signed for lit in c) for c in hard):
        raise ValueError('model violates the hard formula')
    if decision:
        return status, model, None

    cost = 0
    partial = len(signed) < declared_nv
    for clause, weight in zip(formula.soft, formula.wght):
        if any(lit in signed for lit in clause):
            continue
        if hardening and weight > hardening['upper']:
            raise ValueError('model violates a hardened clause')
        if partial:
            missing = [lit for lit in clause if -lit not in signed]
            if missing and reported_cost is None:
                raise ValueError('partial assignment leaves the cost undetermined')
            if any(lit < 0 for lit in missing):
                continue
        cost += weight
    if reported_cost is not None and reported_cost != cost:
        raise ValueError('reported cost differs from the model cost')
    return status, model, cost


def solve_external(wcnf, workdir, solver_path, timeout=0, greedy_cost=None, *, backend=None, solver_args=None, deadline=0):
    # Legacy WCNF repeats top as a clause weight. WMaxCDCL reads those
    # weights into int64_t and can report false UNSAT after overflow.
    backend = backend or ('MAXHS' if os.path.basename(solver_path).lower().startswith('maxhs') else None)
    issue = external_weight_issue(wcnf.topw, backend)
    if issue:
        wcnf._weight_issue = f'{issue}, top={wcnf.topw}'
        return -1, None, 'UNSUPPORTED'
    with tempfile.NamedTemporaryFile(suffix='.wcnf', dir=workdir, delete=False) as f:
        wcnf_path = f.name
    try:
        _write_wcnf(wcnf, wcnf_path)
        cmd = [solver_path]
        if backend == 'MAXHS':
            cmd.extend(['-printSoln', '-printSoln-old-format'])
        if backend == 'UWRMAXSAT' and '-m' not in (solver_args or []):
            cmd.extend(['-m', '-bm'])
        if deadline:
            remaining = deadline - time.time()
            if remaining <= 0:
                return -1, None, 'TIMEOUT'
            timeout = min(timeout, remaining) if timeout else remaining
        if timeout and timeout > 0 and backend not in ('UWRMAXSAT', 'EVALMAXRES'):
            cmd.append(f'-cpu-lim={max(1, int(timeout))}')
        cmd.extend(solver_args or [])
        cmd.append(wcnf_path)
        wcnf._external_command = cmd
        timed_out = False
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout if timeout and timeout > 0 else None)
            output, returncode = proc.stdout or '', proc.returncode
            accepted_codes = (0, 10, 20, 30) if backend else (0, 1, 10, 20, 30)
            if returncode not in accepted_codes:
                raise RuntimeError(f'external solver failed: rc={returncode}; {(proc.stderr or "")[-2000:]}')
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ''
            if isinstance(output, bytes):
                output = output.decode(errors='replace')
            returncode, timed_out = 0, True
        try:
            status, assignment, cost = read_solver_answer(output.splitlines(), returncode, wcnf)
        except (ValueError, IndexError):
            return -1, None, 'INVALID'
        if timed_out and status == 'UNKNOWN':
            status = 'TIMEOUT'
        return cost if cost is not None else -1, assignment, status
    finally:
        os.unlink(wcnf_path)


def build_and_solve(problem, encoding, cfg, solver='RC2', collect_timings=True, output_path=None,
                    *, on_built=None, on_verify=None):
    """Solve and check the original problem, with optional experiment phase callbacks."""
    t_start = time.time()

    # Build WCNF
    build_result = build_wcnf(problem, encoding, cfg, collect_timings=collect_timings)
    if collect_timings:
        wcnf, name2idx, build_timings, vpool = build_result
    else:
        wcnf, name2idx, vpool = build_result
        build_timings = {}

    if on_built is not None:
        on_built(wcnf, build_timings)

    if output_path is not None:
        _write_wcnf(wcnf, output_path)

    processed_problem = wcnf._processed_problem

    # Solve
    t_solve = time.time()
    solver_upper = solver.upper()
    sent, hardening = wcnf, None
    if cfg.solve_deadline and t_solve >= cfg.solve_deadline:
        cost, assignment, ext_solver_status = -1, None, 'TIMEOUT'
    elif solver_upper == 'RC2':
        cost, assignment = _timed_rc2(wcnf, cfg.solve_deadline) if cfg.solve_deadline else solve_rc2(wcnf)
        ext_solver_status = 'TIMEOUT' if assignment is None else ('OPTIMAL' if cost >= 0 else 'UNSAT')
    elif solver_upper in ('MAXHS', 'WMAXCDCL', 'OPENWBO', 'UWRMAXSAT', 'EVALMAXRES'):
        path_map = {
            'MAXHS': cfg.maxhs_path,
            'WMAXCDCL': cfg.wmaxcdcl_path,
            'OPENWBO': cfg.openwbo_path,
            'UWRMAXSAT': cfg.uwrmaxsat_path,
            'EVALMAXRES': cfg.evalmaxres_path,
        }
        if cfg.harden_overflow:
            sent, hardening = prepare_external_formula(wcnf, solver_upper, encoding, name2idx, vpool.obj2id)
        cost, assignment, ext_solver_status = solve_external(
            sent,
            cfg.workdir,
            path_map[solver_upper],
            timeout=getattr(cfg, 'external_solver_timeout', 0),
            deadline=getattr(cfg, 'solve_deadline', 0),
            backend=solver_upper, solver_args=cfg.external_solver_args.get(solver_upper, [])
        )
    else:
        raise ValueError(f"Unsupported solver: {solver}")
    if hardening and (ext_solver_status == 'UNSAT' or
                      (ext_solver_status == 'OPTIMAL' and cost > hardening['upper'])):
        ext_solver_status = 'INVALID'
    solve_time = time.time() - t_solve

    total_soft_weight = sum(wcnf.wght)
    objective_exact = None
    objective_value = None
    if cost >= 0 and ext_solver_status in ('OPTIMAL', 'FEASIBLE'):
        alpha, beta = cost_recovery(wcnf)
        objective_exact = alpha * cost + beta
        objective_value = int(objective_exact) if objective_exact.denominator == 1 else float(objective_exact)

    total_time = time.time() - t_start

    use_decomp = (
        encoding == 'BIN' and
        cfg is not None and
        getattr(cfg, 'use_decomposition', False)
    )

    result = {
        'encoding': encoding,
        'use_decomposition': use_decomp,
        'solver': solver,
        'solver_status': ext_solver_status,
        'objective_value': objective_value,
        'objective_value_exact': str(objective_exact) if objective_exact is not None else None,
        'processed_problem': processed_problem,
        'maxsat_cost': cost,
        'total_soft_weight': total_soft_weight,
        'num_variables': wcnf.nv,
        'num_hard_clauses': len(wcnf.hard),
        'num_soft_clauses': len(wcnf.soft),
        'top_weight': wcnf.topw,
        'assignment': assignment,
        'name2idx': name2idx,
        'vpool': vpool
    }
    result['encoding_stats'] = wcnf._encoding_stats
    if hardening:
        result['encoding_stats']['hardening'] = hardening
    result['external_command'] = getattr(sent, '_external_command', None)
    if ext_solver_status == 'UNSUPPORTED':
        result['error'] = sent._weight_issue
        result['verified'] = False

    if collect_timings:
        result['timings'] = {
            **build_timings,
            'solve': solve_time,
            'total': total_time
        }

    if hasattr(wcnf, '_preprocess_meta') and wcnf._preprocess_meta is not None:
        result['preprocess_meta'] = wcnf._preprocess_meta

    if ext_solver_status in ('OPTIMAL', 'FEASIBLE'):
        if on_verify is not None:
            on_verify()
        check_start = time.time()
        check_result = result
        if ext_solver_status == 'FEASIBLE':
            check_result = {**result, 'objective_value': None, 'objective_value_exact': None}
        valid, report = verify_solution(problem, check_result, encoding)
        if valid and ext_solver_status == 'FEASIBLE':
            result['encoded_objective_value_exact'] = result['objective_value_exact']
            result['objective_value_exact'] = report['computed_objective_exact']
            result['objective_value'] = report['computed_objective']
            report['reported_objective'] = result['objective_value']
        result['verification'] = report
        result['verified'] = valid
        if collect_timings:
            result['timings']['verify'] = time.time() - check_start
        if not valid:
            result['solver_status'] = 'INVALID'
    return result
