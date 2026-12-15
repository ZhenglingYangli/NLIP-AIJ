"""Shared expansion of one-hot and unary monomials in domain order."""
import itertools
import time

from pysat.formula import WCNF


class EncodingTimeoutError(TimeoutError):
    """An encoding phase exceeded the caller's deadline."""


def _check_deadline(deadline):
    if deadline > 0 and time.time() > deadline:
        raise EncodingTimeoutError('Encoding deadline exceeded')


def _products(terms, problem, name2idx, vpool, encoding, lb_map, deadline):
    """Yield nonzero products of OH values or UNA finite differences."""
    unary = encoding == 'UNA'
    for term in terms:
        _check_deadline(deadline)
        powers = term.get('vars') or {}
        coefficient = int(term.get('c', 1))
        if not powers or not coefficient:
            continue

        factors = []
        for name in sorted(powers):
            q = name2idx[name]
            meta = problem['variables'][name]
            upper = int(meta.get('ub', 0))
            if lb_map is not None and name in lb_map:
                upper -= int(meta.get('lb', 0))
            shift = int(lb_map.get(name, 0)) if lb_map else 0
            power = int(powers[name])
            values = []
            # A mixed finite difference of a monomial factors by variable.
            # OH index zero may still have nonzero value after a shift.
            for r in range(1 if unary else 0, upper + 1):
                _check_deadline(deadline)
                value = (r + shift) ** power
                if unary:
                    value -= (r + shift - 1) ** power
                if value:
                    x = vpool.id(f'x_{q}@{r}')
                    values.append((x, -x, value))
            if not values:
                break
            factors.append(values)
        else:
            for i, row in enumerate(itertools.product(*factors)):
                if i % 2000 == 0:
                    _check_deadline(deadline)
                weight = coefficient
                for _, _, value in row:
                    weight *= value
                yield row, weight


def constraint_indicators(terms, problem, name2idx, vpool, encoding, lb_map, deadline):
    """Collect PB inputs directly. Constraint products require both implications."""
    literals, weights, hard = [], [], []
    for row, weight in _products(terms, problem, name2idx, vpool, encoding, lb_map, deadline):
        if len(row) == 1:
            z = row[0][0]
        else:
            # Only domain literals need names for solution recovery.
            z = vpool.id()
            neg_z = -z
            reverse = [z]
            for x, neg_x, _ in row:
                hard.append([neg_z, x])
                reverse.append(neg_x)
            hard.append(reverse)
        literals.append(z)
        weights.append(weight)
    return literals, weights, hard


def _merged_products(terms, *args):
    """Sum coefficients of identical indicator products before choosing their sign."""
    groups = {}
    for term in terms:
        support = tuple(sorted(term.get('vars') or {}))
        groups.setdefault(support, []).append(term)
    for group in groups.values():
        if len(group) == 1:
            yield from _products(group, *args)
            continue
        weights = {}
        for row, weight in _products(group, *args):
            key = tuple(x for x, _, _ in row)
            weights[key] = weights.get(key, 0) + weight
        for key, weight in weights.items():
            if weight:
                yield tuple((x, -x, None) for x in key), weight


def indicator_objective(problem, name2idx, vpool, encoding, lb_map, deadline, merge=False):
    """Keep unit soft clauses before direct negative products, as in the original WCNF."""
    formula, direct = WCNF(), WCNF()
    negative_total = 0
    terms = problem['objective'].get('terms', [])
    products = _merged_products if merge else _products
    for row, weight in products(terms, problem, name2idx, vpool, encoding, lb_map, deadline):
        if len(row) == 1:
            x, neg_x, _ = row[0]
            formula.append([x if weight > 0 else neg_x], weight=abs(weight))
        elif weight < 0:
            direct.append([neg_x for _, neg_x, _ in row], weight=-weight)
        else:
            # Maximization rewards z, so z -> AND(row) suffices here.
            z = vpool.id()
            neg_z = -z
            for x, _, _ in row:
                formula.hard.append([neg_z, x])
            formula.append([z], weight=weight)
        if weight < 0:
            negative_total -= weight

    if not formula.soft:
        formula = direct
    elif direct.soft:
        formula.soft.extend(direct.soft)
        formula.wght.extend(direct.wght)
        formula.topw += direct.topw - 1
        formula.nv = max(formula.nv, direct.nv)
    if negative_total:
        formula._neg_soft_total = negative_total
    return formula
