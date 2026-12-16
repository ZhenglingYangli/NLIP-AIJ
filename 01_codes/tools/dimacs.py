"""Read DIMACS input tokens and validate SAT and MaxSAT answers."""
from __future__ import annotations

from typing import Iterator


def iter_dimacs_ints(lines: Iterator[str]) -> Iterator[int]:
    for line in lines:
        line = line.strip()
        if not line or line.startswith('c'):
            continue
        if line.startswith('p'):
            # The caller handles the header separately.
            continue
        for tok in line.split():
            try:
                yield int(tok)
            except Exception:
                continue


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
