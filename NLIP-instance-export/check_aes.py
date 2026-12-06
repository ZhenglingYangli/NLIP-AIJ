"""Check complete exported AES formulas against the authors' reference assignments."""
from fractions import Fraction
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent


def verify(folder, batch):
    from convert_instances import attach, load_recovery
    plan = json.loads((batch / 'plan.json').read_text())
    attach(plan['repo'])
    from pysat.formula import WCNF
    from pysat.solvers import Solver
    from tools.verify import verify_values, verify_solution
    job = json.loads((folder / 'job.json').read_text())
    import psutil
    psutil.Process().cpu_affinity([job['cpu']])
    references = json.loads((HERE / 'aes_reference.json').read_text())
    ref = references[Path(job['input']).stem]
    witness = ref['witness']
    expected = Fraction(ref['objective'])
    recovery = load_recovery(folder / 'recovery.pkl')
    original = recovery['original_problem']
    assert verify_values(original, witness)[0] == expected
    formula = WCNF(from_file=str(folder / 'formula.wcnf'))
    assert sum(formula.wght) == recovery['total_soft_weight']
    assumptions = []
    for name, info in recovery['processed_problem']['variables'].items():
        width = int(info['ub']) - int(info['lb'])
        value = witness[name] - recovery['preprocess_meta'].get('variable_shifts', {}).get(name, 0) - int(info['lb'])
        assert 0 <= value <= width, name
        q = recovery['name2idx'][name]
        bits = range(width + 1) if job['encoding'] == 'OH' else range(1, width + 1) if job['encoding'] == 'UNA' else range(max(1, width.bit_length()))
        for bit in bits:
            lit = recovery['literal_ids'][f'x_{q}@{bit}']
            truth = value == bit if job['encoding'] == 'OH' else value >= bit if job['encoding'] == 'UNA' else bool(value & (1 << bit))
            assumptions.append(lit if truth else -lit)
    with Solver(name='g4', bootstrap_with=formula.hard) as solver:
        assert solver.solve(assumptions=assumptions), 'reference assignment has no SAT extension'
        model = solver.get_model()
    signed = set(model)
    assert all(any(lit in signed for lit in clause) for clause in formula.hard)
    cost = sum(w for clause, w in zip(formula.soft, formula.wght) if not any(lit in signed for lit in clause))
    shifted = (sum(formula.wght) - cost - recovery['neg_soft_total']) * recovery['weight_gcd']
    meta = recovery['preprocess_meta'].get('objective', {})
    objective = Fraction(shifted) * Fraction(meta.get('scale_gcd', 1), meta.get('scale_lcm', 1)) + meta.get('constant_shift', 0)
    if meta.get('sense_flip', False):
        objective = -objective
    assert objective == expected, (objective, expected)
    valid, report = verify_solution(original, {
        'assignment': model, 'vpool': SimpleNamespace(obj2id=recovery['literal_ids']),
        'name2idx': recovery['name2idx'], 'processed_problem': recovery['processed_problem'],
        'preprocess_meta': recovery['preprocess_meta'], 'objective_value_exact': str(objective)}, job['encoding'])
    assert valid and report['var_values'] == witness, report['errors']
    print('AIJ_RESULT ' + json.dumps({'status': 'CHECKED', 'verified': True, 'objective_exact': str(objective)}), flush=True)


def check_batch(batch):
    from convert_instances import attach, write_json
    plan = json.loads((batch / 'plan.json').read_text())
    attach(plan['repo'])
    from internal.supervisor import supervise
    records = []
    for task in plan['tasks']:
        folder = batch / task['id']
        encoded = json.loads((folder / 'result.json').read_text()) if (folder / 'result.json').exists() else {'status': 'NOT_RUN'}
        if encoded['status'] != 'ENCODED':
            records.append({'id': task['id'], 'status': encoded['status'], 'verified': False})
            continue
        check = folder / 'reference-check'
        check.mkdir(exist_ok=True)
        limits = dict(solve_seconds=120, verify_seconds=0, outer_seconds=120, memory_gib=16, poll_seconds=.1)
        result = supervise([plan['python'], '-u', str(HERE / 'check_aes.py'), str(folder), str(batch)], check, limits, threading.Event())
        write_json(check / 'result.json', result)
        records.append({'id': task['id'], 'status': result['status'], 'verified': result.get('verified', False),
                        'wall_seconds': result['wall_seconds'], 'error': result.get('error')})
    passed = len(records) == 18 and all(r['status'] == 'CHECKED' and r['verified'] for r in records)
    write_json(batch / 'aes-check.json', {'passed': passed, 'expected': 18, 'results': records})
    print('AES CHECK PASSED' if passed else 'AES CHECK INCOMPLETE OR FAILED', flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    try:
        verify(Path(sys.argv[1]), Path(sys.argv[2]))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print('AIJ_RESULT ' + json.dumps({'status': 'INVALID', 'verified': False, 'error': str(exc)}), flush=True)
        raise SystemExit(1)
