"""Exact cost filtering for separable integer quadratics with linear constraints."""

from collections import Counter
from fractions import Fraction
from itertools import product
from math import lcm, prod


def _prices(a, b, rows, box):
    """Suggest nonnegative Lagrange multipliers in a small rational LP."""
    import z3

    dual = z3.Optimize()
    dual.set(timeout=1000)
    prices = [z3.Real(f'price{i}') for i in range(len(rows))]
    minima = {v: z3.Real(f'min{i}') for i, v in enumerate(box)}
    dual.add(*(p >= 0 for p in prices))
    for v, (lo, hi) in box.items():
        linear = z3.Sum([p*w[v] for p, (w, _) in zip(prices, rows) if v in w]) + b[v]
        dual.add(*(minima[v] <= (a[v]*t+linear)*t for t in range(lo, hi+1)))
    dual.maximize(z3.Sum(list(minima.values()))-z3.Sum(
        [p*d for p, (_, d) in zip(prices, rows)]))
    if dual.check() != z3.sat:
        return []
    model = dual.model()
    return [model.eval(p, model_completion=True).as_fraction() for p in prices]


def _groups(free, rows):
    """Connect free variables only through positive-price rows."""
    while free:
        group = {min(free)}
        size = 0
        while len(group) > size:
            size = len(group)
            for weights, _ in rows:
                if group.intersection(weights):
                    group.update(weights)
        free -= group
        yield group, [(w, b) for w, b in rows if group.intersection(w)]


def _search(group, rows, box, choices, budget, limit):
    """Minimize local losses and row slacks, also conditional on each value."""
    def impact(v):
        return (box[v][1]-box[v][0])*sum(abs(w.get(v, 0)) for w, _ in rows)

    order = sorted(group, key=lambda v: (-impact(v), v))
    extrema = [(0, 0)]*len(rows)
    suffix = {}
    for v in reversed(order):
        weights = [w.get(v, 0) for w, _ in rows]
        suffix[v] = weights, extrema
        extrema = [(a+min(k*box[v][0], k*box[v][1]), b+max(k*box[v][0], k*box[v][1]))
                   for k, (a, b) in zip(weights, extrema)]
    minima = {v: {} for v in order}
    best, witness, trials = budget+1, None, 0

    def visit(i, cost, remaining, point):
        nonlocal best, witness, trials
        if i == len(order):
            cost += sum(remaining)
            if cost < best:
                best, witness = cost, point
            for v, t in zip(order, point):
                minima[v][t] = min(minima[v].get(t, cost), cost)
            return
        v = order[i]
        weights, limits = suffix[v]
        for loss, t in choices[v]:
            if cost+loss > budget or trials >= limit:
                break
            trials += 1
            residual = [r-k*t for r, k in zip(remaining, weights)]
            if any(r < lo for r, (lo, _) in zip(residual, limits)):
                continue
            # Charge only slack that no choice of the remaining values can consume.
            slack = sum(max(0, r-hi) for r, (_, hi) in zip(residual, limits))
            if cost+loss+slack <= budget:
                visit(i+1, cost+loss, residual, point+(t,))

    visit(0, 0, [b for _, b in rows], ())
    if trials >= limit or witness is None:
        return None
    return best, minima, dict(zip(order, witness)), trials


def _filter_components(box, losses, active, lower, upper, evaluate, limit=20000):
    """Keep every optimum. Never use a partial enumeration as a lower bound."""
    gap = upper-lower
    unit = lcm(gap.denominator, *(q.denominator for table in losses.values() for q in table.values()),
               *(q.denominator for row, rhs in active for q in [*row.values(), rhs]))
    budget = int(gap*unit)
    point = {v: lo for v, (lo, hi) in box.items() if lo == hi}
    base = sum(int(unit*losses[v][t]) for v, t in point.items())
    rows = []
    for weights, rhs in active:
        b = int(unit*(rhs-sum(weights.get(v, 0)*t for v, t in point.items())))
        w = {v: int(unit*c) for v, c in weights.items() if v not in point and c}
        if w:
            rows.append((w, b))
        else:
            base += b
    free = set(box)-point.keys()
    choices = {v: sorted((int(unit*losses[v][t]), t) for t in range(box[v][0], box[v][1]+1))
               for v in free}
    results, trials = [], 0
    for group, local in _groups(free, rows):
        found = _search(group, local, box, choices, budget-base, limit-trials)
        if found is None:
            return None
        best, minima, assignment, count = found
        point.update(assignment)
        trials += count
        results.append((best, minima))
    total = base + sum(best for best, _ in results)
    bound = lower + Fraction(total, unit)
    if evaluate(point) == bound:
        budget = total
    for best, minima in results:
        for v, values in minima.items():
            keep = [t for t, cost in values.items() if total-best+cost <= budget]
            box[v] = min(keep), max(keep)
    return bound, lower+Fraction(budget, unit), trials, len(results)


def filter_separable(objective, constraints, box, upper, evaluate, sign, stats):
    """Recompute f = L + sum(loss_i) + sum(price_j * slack_j) on feasible points."""
    if not constraints or sum(hi-lo for lo, hi in box.values()) > 1024:
        return upper
    a, b = dict.fromkeys(box, 0), dict.fromkeys(box, 0)
    for c, powers in objective:
        if not powers:
            continue
        if len(powers) != 1 or sum(powers.values()) > 2:
            return upper
        v, k = next(iter(powers.items()))
        (a if k == 2 else b)[v] += c
    if min(a.values()) < 0 or not any(a.values()):
        return upper
    rows = []
    for row in constraints:
        if any(sum(p.values()) > 1 for _, p in row):
            continue
        weights = Counter()
        for c, p in row:
            if p:
                weights[next(iter(p))] += c
        if len(weights) > 1:
            rows.append((weights, -sum(c for c, p in row if not p)))
    if not rows or len(rows) > 64:
        return upper

    active = []
    lower = sum(c for c, p in objective if not p)
    for price, (weights, cap) in zip(_prices(a, b, rows, box), rows):
        if price <= 0:
            continue
        w = {v: price*c for v, c in weights.items()}
        active.append((w, price*cap))
        lower -= price*cap
        for v, c in w.items():
            b[v] += c
    if not active:
        return upper
    losses, ties = {}, {}
    for v, (lo, hi) in box.items():
        costs = {x: (a[v]*x+b[v])*x for x in range(lo, hi+1)}
        base = min(costs.values())
        lower += base
        losses[v] = {x: c-base for x, c in costs.items()}
        ties[v] = [x for x, c in costs.items() if c == base]
    stats['relaxation_bound'] = str(sign*lower)
    if prod(map(len, ties.values())) <= 512:
        for values in product(*ties.values()):
            value = evaluate(dict(zip(ties, values)))
            if value is not None and (upper is None or value < upper):
                upper = value
                if upper == lower:
                    break
    if upper is None:
        return None
    for v, table in losses.items():
        keep = [x for x, cost in table.items() if cost <= upper-lower]
        box[v] = min(keep), max(keep)
    stats['after_pricing'] = sum(hi-lo+1 for lo, hi in box.values())
    stats['pricing_incumbent'] = str(sign*upper)
    if upper > lower:
        result = _filter_components(box, losses, active, lower, upper, evaluate)
        if result:
            bound, upper, trials, count = result
            stats.update(component_bound=str(sign*bound), component_trials=trials, components=count)
    return upper
