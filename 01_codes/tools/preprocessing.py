#!/usr/bin/env python3
from typing import Dict, Any, List, Tuple
from fractions import Fraction
from math import ceil, comb, floor, gcd, lcm
import copy

from .arithmetic import number


def _expand_term_by_shifts(term: Dict[str, Any], shift_map: Dict[str, int]) -> Tuple[List[Tuple[Fraction, Dict[str, int]]], Fraction]:
    c = number(term.get('c', 1))
    var_pows: Dict[str, int] = {vn: int(ep) for vn, ep in term.get('vars', {}).items()}

    # Incremental expansion
    partial: List[Tuple[Fraction, Dict[str, int]]] = [(c, {})]
    for v, k in var_pows.items():
        d = int(shift_map.get(v, 0))
        new_partial: List[Tuple[Fraction, Dict[str, int]]] = []
        for coeff, vp in partial:
            # (Y + d)^k = sum_{j=0}^{k} C(k,j) * Y^j * d^(k-j)
            for j in ([k] if d == 0 else range(k + 1)):
                coef2 = coeff * comb(k, j) * d ** (k - j)
                vp2 = dict(vp)
                if j > 0:
                    vp2[v] = vp2.get(v, 0) + j
                new_partial.append((coef2, vp2))
        partial = new_partial

    # Merge like terms
    acc: Dict[Tuple[Tuple[str, int], ...], Fraction] = {}
    const_sum = Fraction(0, 1)
    for coeff, vp in partial:
        if not vp:
            const_sum += coeff
        else:
            key = tuple(sorted((vn, exp) for vn, exp in vp.items() if exp != 0))
            if key:
                acc[key] = acc.get(key, Fraction(0, 1)) + coeff
            else:
                const_sum += coeff

    items: List[Tuple[Fraction, Dict[str, int]]] = []
    for key, coef in acc.items():
        if coef == 0:
            continue
        vp = {vn: exp for vn, exp in key}
        items.append((coef, vp))
    return items, const_sum


def _canonicalize_polynomial(terms: List[Dict[str, Any]], shift_map: Dict[str, int]) -> Tuple[List[Dict[str, Any]], Fraction]:
    items_total: Dict[Tuple[Tuple[str, int], ...], Fraction] = {}
    const_total = Fraction(0, 1)
    for t in terms or []:
        items, const_sum = _expand_term_by_shifts(t, shift_map)
        const_total += const_sum
        for coef, vp in items:
            key = tuple(sorted(vp.items()))
            items_total[key] = items_total.get(key, Fraction(0, 1)) + coef
    new_terms: List[Dict[str, Any]] = []
    for key, coef in items_total.items():
        if coef == 0:
            continue
        new_terms.append({'c': coef, 'vars': dict(key)})
    return new_terms, const_total


def _reduce_binary_powers(terms: List[Dict[str, Any]], variables: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:

    acc: Dict[Tuple[Tuple[str, int], ...], Fraction] = {}
    for t in terms or []:
        coeff = number(t.get('c', 0))
        if coeff == 0:
            continue

        raw_vars = t.get('vars', {}) or {}
        reduced_vars: Dict[str, int] = {}
        for vn, power in raw_vars.items():
            p = int(power)
            if p <= 0:
                continue
            info = variables.get(vn, {}) or {}
            lb = int(info.get('lb', 0))
            ub = int(info.get('ub', 0))
            # x in {0,1} => x^k == x for all k>=1
            reduced_vars[vn] = 1 if (lb == 0 and ub == 1) else p

        key = tuple(sorted((vn, exp) for vn, exp in reduced_vars.items() if exp != 0))
        acc[key] = acc.get(key, Fraction(0, 1)) + coeff

    merged: List[Dict[str, Any]] = []
    for key, coef in acc.items():
        if coef == 0:
            continue
        merged.append({'c': coef, 'vars': dict(key)})
    return merged


def _integerize_polynomial(terms, rhs, scale_limit):
    coeffs = [number(t.get('c', 0)) for t in terms]
    rhs_frac = number(rhs) if rhs is not None else None
    values = coeffs + ([rhs_frac] if rhs_frac is not None else [])
    factor = lcm(*(v.denominator for v in values))
    if factor > scale_limit:
        raise ValueError(f'exact integerization requires scale {factor}, limit is {scale_limit}')
    scaled = [int(v * factor) for v in values]
    divisor = gcd(*scaled) or 1
    int_coeffs = [v // divisor for v in scaled[:len(coeffs)]]
    int_rhs = scaled[-1] // divisor if rhs_frac is not None else None
    result = [{'c': c, 'vars': dict(t.get('vars', {}))}
              for t, c in zip(terms, int_coeffs) if c]
    return result, int_rhs, (factor, divisor)

def _iter_constraint_atoms(constraints: List[Dict[str, Any]]):
    """Yield atoms for dependency checks without treating OR branches as AND."""
    for cons in constraints or []:
        if cons.get('type') == 'disjunction':
            for branch in cons.get('disjuncts', []) or []:
                for atom in branch:
                    yield atom
        else:
            yield cons


def _probe_binary_variables(terms, variables, constraints):
    """Fix only unconstrained binary variables with a globally monotone objective."""
    constrained = {v for a in _iter_constraint_atoms(constraints)
                   for t in a.get('terms', []) for v in t.get('vars', {})}
    slopes = {v: [0, 0] for v, info in variables.items()
              if info['lb'] == 0 and info['ub'] == 1 and v not in constrained}
    if not slopes:
        return {}
    for t in terms:
        c = number(t.get('c', 0))
        powers = t.get('vars', {})
        candidates = powers.keys() & slopes.keys()
        if not candidates:
            continue
        # Eligible binary factors have upper bound one, so their removal
        # leaves this product unchanged for every candidate in the term.
        upper_product = 1
        for name, power in powers.items():
            upper_product *= variables[name]['ub'] ** power
        lo, hi = (c, c) if len(powers) == 1 else (min(0, c * upper_product), max(0, c * upper_product))
        for v in candidates:
            slopes[v][0] += lo
            slopes[v][1] += hi
    return {v: (1 if lo > 0 else 0) for v, (lo, hi) in slopes.items() if lo > 0 or hi < 0}

def _substitute_fixed_variables(terms, fixed):
    acc = {}
    constant = Fraction(0)
    for t in terms:
        coeff = number(t.get('c', 0))
        remaining = {}
        for v, power in t.get('vars', {}).items():
            if v in fixed:
                coeff *= fixed[v] ** power
            else:
                remaining[v] = power
        if remaining:
            key = tuple(sorted(remaining.items()))
            acc[key] = acc.get(key, Fraction(0)) + coeff
        else:
            constant += coeff
    return [{'c': c, 'vars': dict(k)} for k, c in acc.items() if c], constant

def _bound_tightening(constraints, variables, max_rounds=10):
    """Propagate exact rational bounds from complete linear constraints."""
    linear = []
    for con in constraints:
        if con.get('type') == 'disjunction':
            continue
        terms, constant = _canonicalize_polynomial(con.get('terms', []), {})
        if any(sum(t['vars'].values()) != 1 for t in terms):
            continue
        coeffs = {next(iter(t['vars'])): t['c'] for t in terms}
        linear.append((coeffs, con.get('rel', con.get('sense', '<=')),
                       number(con.get('rhs', 0)) - constant))
    total = 0
    for _ in range(max_rounds):
        changed = False
        for coeffs, rel, rhs in linear:
            contributions = {v: sorted((c * variables[v]['lb'], c * variables[v]['ub']))
                             for v, c in coeffs.items()}
            sum_min = sum((ends[0] for ends in contributions.values()), Fraction(0))
            sum_max = sum((ends[1] for ends in contributions.values()), Fraction(0))
            for v, c in coeffs.items():
                info = variables[v]
                lo, hi = info['lb'], info['ub']
                if lo > hi:
                    return total
                old_min, old_max = contributions[v]
                other_min, other_max = sum_min - old_min, sum_max - old_max
                new_lo, new_hi = lo, hi
                if rel in ('<=', '<', '=', '=='):
                    bound = (rhs - other_min) / c
                    if c > 0:
                        new_hi = min(new_hi, ceil(bound) - 1 if rel == '<' else floor(bound))
                    else:
                        new_lo = max(new_lo, floor(bound) + 1 if rel == '<' else ceil(bound))
                if rel in ('>=', '>', '=', '=='):
                    bound = (rhs - other_max) / c
                    if c > 0:
                        new_lo = max(new_lo, floor(bound) + 1 if rel == '>' else ceil(bound))
                    else:
                        new_hi = min(new_hi, ceil(bound) - 1 if rel == '>' else floor(bound))
                if (new_lo, new_hi) != (lo, hi):
                    total += new_lo - lo + hi - new_hi
                    info.update(lb=new_lo, ub=new_hi)
                    changed = True
                    if new_lo > new_hi:
                        return total
                    new_min, new_max = sorted((c * new_lo, c * new_hi))
                    sum_min += new_min - old_min
                    sum_max += new_max - old_max
                    contributions[v] = new_min, new_max
        if not changed:
            break
    return total

def preprocess_problem(problem, denom_cap=10**6, scale_limit=10**6,
                       enable_min_to_max=True, enable_integerize=True,
                       enable_optimizations=True, project_bounds=False):
    """Normalize to nonnegative integer variables and a maximization objective.

    Normalization preserves mathematical meaning even when optional bound
    propagation and objective probing are disabled.
    """
    prob = copy.deepcopy({k: v for k, v in problem.items() if k != '_smt_assertions'})
    # API callers may reuse a domain dictionary. Shifts and propagation are per variable.
    variables = prob['variables'] = {v: dict(d) for v, d in prob.get('variables', {}).items()}
    obj = prob.setdefault('objective', {'sense': 'max', 'terms': []})
    constraints = prob.setdefault('constraints', [])
    for v, info in variables.items():
        info['lb'] = ceil(number(info['lb']))
        info['ub'] = floor(number(info['ub']))
    for a in _iter_constraint_atoms(constraints):
        a['terms'] = a.get('terms', a.get('lhs', []))
        rel = a.get('rel', a.get('sense', '<='))
        if rel not in ('<=', '<', '>=', '>', '=', '=='):
            raise ValueError(f'unsupported relation: {rel}')
    all_terms = list(obj.get('terms', [])) + [t for a in _iter_constraint_atoms(constraints) for t in a['terms']]
    for t in all_terms:
        for v, power in list(t.get('vars', {}).items()):
            if v not in variables or int(power) != power or power < 0:
                raise ValueError(f'invalid polynomial factor: {v}^{power}')
            if power == 0:
                del t['vars'][v]
    if enable_optimizations and all(v['lb'] <= v['ub'] for v in variables.values()):
        _bound_tightening(constraints, variables)
    projection = None
    if (project_bounds and '_smt_assertions' not in problem
            and all(v['lb'] <= v['ub'] for v in variables.values())):
        from .projection import project_domains
        projection = project_domains(prob)
        if projection and projection['after_objective'] < projection['before']:
            _bound_tightening(constraints, variables)
            projection['after_linear'] = sum(
                max(0, d['ub']-d['lb']+1) for d in variables.values())
    infeasible = any(v['lb'] > v['ub'] for v in variables.values())
    if infeasible:
        constraints.append({'terms': [], 'rel': '==', 'rhs': 1})
        for v in variables.values():
            v['ub'] = max(v['ub'], v['lb'])
    shifts = {v: i['lb'] for v, i in variables.items() if i['lb']}
    for i in variables.values():
        i['ub'] -= i['lb']
        i['lb'] = 0
    terms, constant = _canonicalize_polynomial(obj.get('terms', []), shifts)
    terms = _reduce_binary_powers(terms, variables)
    sense = str(obj.get('sense', 'max')).lower()
    if sense not in ('max', 'maximize', 'maximum', 'min', 'minimize', 'minimum'):
        raise ValueError(f'unsupported objective sense: {sense}')
    flip = sense.startswith('min')
    if flip:
        terms = [{'c': -t['c'], 'vars': t['vars']} for t in terms]
        constant = -constant
    if not enable_integerize and any(number(t['c']).denominator != 1 for t in terms):
        raise ValueError('fractional coefficients require integerization')
    terms, _, (lcm, divisor) = _integerize_polynomial(terms, None, scale_limit * 100)
    probed = _probe_binary_variables(terms, variables, constraints) if enable_optimizations and not infeasible else {}
    if probed:
        terms, added = _substitute_fixed_variables(terms, probed)
        constant += added * Fraction(divisor, lcm)

    def transform_atom(a):
        ts, const = _canonicalize_polynomial(a['terms'], shifts)
        ts = _reduce_binary_powers(ts, variables)
        if probed:
            ts, added = _substitute_fixed_variables(ts, probed)
            const += added
        rhs = number(a.get('rhs', 0)) - const
        if not enable_integerize and (rhs.denominator != 1 or any(t['c'].denominator != 1 for t in ts)):
            raise ValueError('fractional constraints require integerization')
        ts, rhs, _ = _integerize_polynomial(ts, rhs, scale_limit)
        return {'terms': ts, 'rel': a.get('rel', a.get('sense', '<=')), 'rhs': rhs}

    prob['constraints'] = [
        {'type': 'disjunction', 'disjuncts': [[transform_atom(a) for a in b] for b in c['disjuncts']]}
        if c.get('type') == 'disjunction' else transform_atom(c) for c in constraints]
    for v in probed:
        del variables[v]
    prob['objective'] = {'sense': 'max', 'terms': [{'c': int(t['c']), 'vars': t['vars']} for t in terms]}
    meta = {'variable_shifts': shifts, 'constraints': [], 'objective': {
        'sense_flip': flip, 'scale_lcm': lcm, 'scale_gcd': divisor,
        'scale': Fraction(lcm, divisor), 'constant_shift': constant,
        'probed_variables': probed}}
    if projection:
        meta['projection'] = projection
    return prob, meta
