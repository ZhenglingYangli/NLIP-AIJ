"""Tighten integer boxes using necessary polynomial inequalities before encoding."""
from collections import Counter
from fractions import Fraction
from itertools import combinations
from math import ceil, isqrt, lcm, prod

from .arithmetic import number
from .verify import verify_values


def quadratic_interval(a, b, c, lo, hi):
    """Enclose all integers satisfying a*x² + b*x + c <= 0."""
    if a > 0:
        disc = b*b - 4*a*c
        if disc < 0:
            return 1, 0
        t = isqrt(disc)
        return max(lo, -((b+t)//(2*a))), min(hi, (t-b)//(2*a))
    if a == 0 and b:
        if b > 0:
            return lo, min(hi, -c//b)
        return max(lo, -(c//b)), hi
    # A concave row has its minimum at an endpoint.
    if min((a*lo+b)*lo, (a*hi+b)*hi) + c > 0:
        return 1, 0
    return lo, hi


def _univariate_min(a, b, lo, hi):
    """An integer minimizer of a*x² + b*x on a bounded interval."""
    if a <= 0:
        return lo if a*(lo+hi)+b >= 0 else hi
    return min(hi, max(lo, -((a+b)//(2*a))))


def _ellipsoid(matrix, linear, constant, names, seed, support):
    """Project x'Qx + b'x + c <= 0 via the diagonal of the exact inverse."""
    n = len(linear)
    factors = []
    rows = [[Fraction(v) for v in row] + [Fraction(i == j) for j in range(n)]
            for i, row in enumerate(matrix)]
    for i, row in enumerate(rows):
        pivot = row[i]
        if pivot <= 0:  # Sylvester criterion failed. Do not cut.
            return {}
        row[:] = [v/pivot for v in row]
        if support is not None:
            factors.append((pivot, row[i+1:n]))
        for k, other in enumerate(rows):
            if k != i and other[i]:
                factor = other[i]
                other[:] = [u-factor*v for u, v in zip(other, row)]
    center = [-sum(x*y for x, y in zip(row[n:], linear))/2 for row in rows]
    if seed is not None:
        seed.update((v, round(m)) for v, m in zip(names, center))
        return {}
    radius = -constant - sum(b*m for b, m in zip(linear, center))/2
    if radius < 0:
        return dict.fromkeys(names, (1, 0))
    result = {}
    for i, m in enumerate(center):
        p, d = m.numerator, m.denominator
        t = isqrt(int(radius * rows[i][n+i] * d*d))
        result[names[i]] = -((t-p)//d), (p+t)//d
    if support is not None:
        support.update(center=center, radius=radius, factors=factors, names=names)
    return result


def _joint_bounds(box, rows, stats, names, factors, center, radius):
    """Enumerate a thin ellipsoid using the saved exact LDL' factors.

    A full pass can exclude unsupported coordinates. Never use a partial hull.
    """
    if prod(box[v][1]-box[v][0]+1 for v in names) <= 8192:
        return
    relevant = [_integer(row) for row in rows if all(set(p).issubset(names) for _, p in row)]
    point, hits = {}, []
    max_visits, max_points = 4096, 512
    visits = count = 0

    def visit(i, remaining):
        nonlocal visits, count
        visits += 1
        if visits > max_visits or count > max_points:
            return
        if i < 0:
            count += 1
            for row in relevant:
                if sum(c*prod(point[v]**k for v, k in p.items()) for c, p in row) > 0:
                    return
            hits.append(point.copy())
            return
        pivot, tail = factors[i]
        mid = center[i] - sum(c*(point[names[j]]-center[j]) for j, c in enumerate(tail, i+1))
        p, d = mid.numerator, mid.denominator
        t = isqrt(int(remaining*d*d/pivot))
        lo, hi = box[names[i]]
        for x in range(max(lo, -((t-p)//d)), min(hi, (p+t)//d)+1):
            point[names[i]] = x
            visit(i-1, remaining-pivot*(x-mid)**2)
            if visits > max_visits or count > max_points:
                break

    visit(len(names)-1, radius)
    if visits > max_visits or count > max_points or not hits:
        return
    for v in names:
        coords = [x[v] for x in hits]
        box[v] = min(coords), max(coords)
    stats.update(ellipsoid_points=count, supported_points=len(hits))


def _slices(terms, x, y, box):
    """Project A(x)y²+B(x)y+C(x) <= 0, then take the hull of viable slices."""
    coeffs = [(c, powers.get(x, 0), powers.get(y, 0)) for c, powers in terms]
    lo, hi = box[x]
    yl, yh = box[y]
    # For constant positive A the discriminant often cancels high powers.
    # Intersect with this necessary interval before enumerating a wide domain.
    if hi-lo > 4096:
        a = sum(c for c, i, j in coeffs if j == 2 and not i)
        if a <= 0 or any(i and j == 2 for _, i, j in coeffs):
            return {}
        b = [(c, i) for c, i, j in coeffs if j == 1]
        poly = {}
        for c, i, j in coeffs:
            if j == 0:
                poly[i] = poly.get(i, 0) + 4*a*c
        for c, i in b:
            for e, k in b:
                poly[i+k] = poly.get(i+k, 0) - c*e
        if any(i > 2 and c for i, c in poly.items()):
            return {}
        lo, hi = quadratic_interval(*(poly.get(i, 0) for i in (2, 1, 0)), lo, hi)
        if hi-lo > 4096:
            return {x: (lo, hi)}
    left, right, bottom, top = hi+1, lo-1, yh+1, yl-1
    for v in range(lo, hi+1):
        row = [0, 0, 0]
        for c, i, j in coeffs:
            row[j] += c * v**i
        first, last = quadratic_interval(row[2], row[1], row[0], yl, yh)
        if first <= last:
            left, right = min(left, v), v
            bottom, top = min(bottom, first), max(top, last)
    return {x: (left, right), y: (bottom, top)}


def _project(terms, box, seed=None, support=None):
    """Get necessary bounds on a row, or request a candidate point via seed."""
    names = sorted({v for _, powers in terms for v in powers})
    if not names:
        return {}
    if any(sum(p.values()) > 2 for _, p in terms):
        if len(names) == 2:
            for x, y in (names, names[::-1]):
                if all(p.get(y, 0) <= 2 for _, p in terms):
                    return _slices(terms, x, y, box)
        return {}
    n = len(names)
    idx = {v: i for i, v in enumerate(names)}
    diag, linear, constant, mixed = [0]*n, [0]*n, 0, []
    for c, p in terms:
        if not p:
            constant += c
        elif len(p) == 1:
            v, power = next(iter(p.items()))
            (diag if power == 2 else linear)[idx[v]] += c
        else:
            x, y = p
            mixed.append((idx[x], idx[y], c))
    if not mixed:
        minima = []
        for v, a, b in zip(names, diag, linear):
            t = _univariate_min(a, b, *box[v])
            if seed is not None:
                seed[v] = t
            minima.append((a*t+b)*t)
        base = constant + sum(minima)
        return {v: quadratic_interval(a, b, base-m, *box[v])
                for v, a, b, m in zip(names, diag, linear, minima)}
    if n == 2 and min(diag) <= 0 and seed is None:
        x, y = sorted(names, key=lambda v: box[v][1]-box[v][0])
        return _slices(terms, x, y, box)
    if n > 32 or min(diag) <= 0:
        return {}
    matrix = [[0]*n for _ in names]
    for i, a in enumerate(diag):
        matrix[i][i] = 2*a
    for i, j, c in mixed:
        matrix[i][j] += c
        matrix[j][i] += c
    return _ellipsoid(matrix, [2*b for b in linear], 2*constant, names, seed, support)


def _incumbent(problem, box, sign, value, start=None):
    """Check a local neighborhood around a relaxed minimum or sweep from zero."""
    point = {v: max(lo, min((start or {}).get(v, 0), hi)) for v, (lo, hi) in box.items()}
    best = value(point)
    if start:
        moves = [(v, k) for v, (lo, hi) in box.items()
                 for k in (point[v]-1, point[v]+1) if lo <= k <= hi]
        for size in range(1, 3 if len(moves) <= 24 else 2):
            for move in combinations(moves, size):
                if size == 2 and move[0][0] == move[1][0]:
                    continue
                trial = value({**point, **dict(move)})
                if trial is not None and (best is None or trial < best):
                    best = trial
        return best
    for v, (lo, hi) in box.items():
        candidates = [point[v]-1, point[v]+1]
        row = [0, 0, 0]
        for term in problem['objective']['terms']:
            powers = term.get('vars', {})
            degree = int(powers.get(v, 0))
            if not degree:
                continue
            if degree > 2:
                break
            c = sign * number(term.get('c', 1))
            for x, k in powers.items():
                if x != v:
                    c *= point[x]**int(k)
            row[degree] += c
        else:
            candidates.append(_univariate_min(row[2], row[1], lo, hi))
        for t in candidates:
            if lo <= t <= hi and t != point[v]:
                trial = value({**point, v: t})
                if trial is not None and (best is None or trial < best):
                    point[v], best = t, trial
    return best


def _linked_points(rows, box):
    """Try the lower ends of simultaneous slices sharing a coordinate."""
    pairs = []
    count = Counter()
    for row in rows:
        names = {v for _, p in row for v in p}
        if len(names) == 2 and any(len(p) == 2 for _, p in row) and all(
                max(p.values(), default=0) <= 2 for _, p in row):
            pairs.append((names, row))
            count.update(names)
    if not count or max(count.values()) < 2:
        return
    pivot = max(sorted(count), key=count.get)
    lo, hi = box[pivot]
    if hi-lo > 256:
        return
    links = [(next(iter(names-{pivot})), row) for names, row in pairs if pivot in names]
    for t in range(lo, hi+1):
        bounds = {**box, pivot: (t, t)}
        for y, row in links:
            lo, hi = _slices(row, pivot, y, bounds)[y]
            if lo > hi:
                break
            bounds[y] = lo, hi
        else:
            yield {v: lo for v, (lo, _) in bounds.items()}


def _integer(terms):
    scale = lcm(*(c.denominator for c, _ in terms))
    return [(int(c*scale), p) for c, p in terms if c]


def _aggregate_rows(rows, box, objective):
    """Project a sum of nonnegative bilinear demands onto one set of factors."""
    priced = {v for c, p in objective for v in p if c}
    demands, products, caps = Counter(), {}, []
    for row in rows:
        terms = [(c, p) for c, p in row if c and p]
        if not terms or any(box[v][0] < 0 for _, p in terms for v in p):
            continue
        rhs = -sum(c for c, p in row if not p)
        if all(c > 0 and sum(p.values()) == 1 for c, p in terms):
            weights = Counter()
            for c, p in terms:
                weights[next(iter(p))] += c
            caps.append((weights, rhs))
        elif rhs < 0 and all(c < 0 and len(p) == 2 and sum(p.values()) == 2
                             and len(priced.intersection(p)) == 1 for c, p in terms):
            key = frozenset(v for _, p in terms for v in p if v in priced)
            demands[key] -= rhs
            group = products.setdefault(key, {})
            for c, p in terms:
                x, y = sorted(p, key=lambda v: v not in priced)
                group.setdefault(x, Counter())[y] -= c

    for key, demand in demands.items():
        # For every x find C_x with sum_y a_xy*y <= C_x. Nonnegative x
        # then gives demand <= sum_x C_x*x <= max(C_x)*sum_x x.
        limits = []
        for coefficients in products[key].values():
            bound = sum(c*box[y][1] for y, c in coefficients.items())
            cap = min((rhs*max(c/w[y] for y, c in coefficients.items())
                       for w, rhs in caps if coefficients.keys() <= w.keys()), default=bound)
            if cap >= bound or cap <= 0:
                break
            limits.append(cap)
        else:
            rhs = ceil(demand/max(limits))
            if rhs > sum(box[v][0] for v in key):
                yield {'terms': [{'c': 1, 'vars': {v: 1}} for v in sorted(key)],
                       'rel': '>=', 'rhs': rhs}


def project_domains(problem):
    """Use necessary rows and a verified cutoff to retain every optimum."""
    variables = problem['variables']
    box = {v: (d['lb'], d['ub']) for v, d in variables.items()}
    if not any(hi-lo > 1 for lo, hi in box.values()):
        return None

    def normalized(row, sign, rhs=0):
        terms = [(sign*number(t.get('c', 1)), {v: int(k) for v, k in t.get('vars', {}).items()})
                 for t in row.get('terms', [])]
        if rhs:
            terms.append((-sign*number(rhs), {}))
        return terms

    def apply(terms, support=None):
        for v, (lo, hi) in _project(_integer(terms), box, support=support).items():
            a, b = box[v]
            box[v] = max(a, lo), min(b, hi)
            if box[v][0] > box[v][1]:
                return False
        return True

    def width():
        return sum(max(0, hi-lo+1) for lo, hi in box.values())

    before = width()
    rows = []
    for row in problem.get('constraints', []):
        if row.get('type') == 'disjunction':
            continue
        rel = row.get('rel', row.get('sense', '<='))
        signs = (1, -1) if rel in ('=', '==') else ((1,) if rel.startswith('<') else (-1,))
        valid = True
        for sign in signs:
            terms = normalized(row, sign, row.get('rhs', 0))
            rows.append(terms)
            valid = apply(terms)
            if not valid:
                break
        if not valid:
            break
    after_rows = width()
    obj = problem['objective']
    sign = 1 if obj.get('sense', 'max').lower().startswith('min') else -1
    bound = None
    stats = {}
    objective = normalized(obj, sign) if len(box) <= 64 and all(a <= b for a, b in box.values()) else []
    if objective:
        cuts = list(_aggregate_rows(rows, box, objective))
        if cuts:
            problem['constraints'].extend(cuts)
            stats['aggregate_rows'] = len(cuts)
    if objective and len(box) <= 32 and not obj.get('factor_blocks'):
        from .relaxation import filter_separable

        def evaluate(point):
            try:
                return sign * verify_values(problem, point)[0]
            except ValueError:
                return None

        bound = _incumbent(problem, box, sign, evaluate)
        bound = filter_separable(objective, rows, box, bound, evaluate, sign, stats)
        degree = max((sum(p.values()) for _, p in objective), default=0)
        if 'relaxation_bound' not in stats and degree == 2:
            seed = {}
            _project(_integer(objective), box, seed)
            if seed:
                trial = _incumbent(problem, box, sign, evaluate, seed)
                if trial is not None and (bound is None or trial < bound):
                    bound = trial
        if bound is None:
            for point in _linked_points(map(_integer, rows), box):
                bound = evaluate(point)
                if bound is not None:
                    break
        if bound is not None:
            support = {}
            apply(objective + [(-bound, {})], support)
            if support:
                _joint_bounds(box, rows, stats, **support)
            if width() < after_rows:
                for row in rows:
                    if any(sum(p.values()) > 1 for _, p in row):
                        apply(row)
            bound *= sign
    for v, (lo, hi) in box.items():
        variables[v].update(lb=lo, ub=hi)
    return {'before': before, 'after_constraints': after_rows, 'after_objective': width(),
            'incumbent': str(bound) if bound is not None else None, **stats}
