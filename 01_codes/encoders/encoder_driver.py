#!/usr/bin/env python3

from pysat.formula import WCNF
from pysat.card import CardEnc
from tools.arithmetic import bound_clauses


class EncodingDriverError(Exception):
    pass


def add_domain_constraints(problem, encoding, name2idx, vpool, wcnf, cfg=None):
    x_fn = lambda q, r: vpool.id(f'x_{q}@{r}')
    use_map = cfg is not None and getattr(cfg, 'use_mapping_shift', False)

    for var_name, meta in problem.get('variables', {}).items():
        q = name2idx[var_name]
        lb = int(meta.get('lb', 0))
        ub = int(meta.get('ub', 0))
        ub_eff = (ub - lb) if use_map else ub

        if encoding == 'OH':
            _ensure_oh_structure(wcnf, x_fn, q, ub_eff, vpool)
        elif encoding == 'UNA':
            _ensure_una_structure(wcnf, x_fn, q, ub_eff)
        elif encoding == 'BIN':
            _ensure_bin_structure(wcnf, x_fn, q, ub_eff)
        else:
            raise EncodingDriverError(f"Unsupported encoding: {encoding}")


def _cost_bound(problem):
    """Select the largest constant saving from a uniform linear cost and sum bound."""
    terms = problem['objective']['terms']
    if any(sum(t['vars'].values()) != 1 for t in terms):
        return None
    cost = {next(iter(t['vars'])): -t['c'] for t in terms}
    best, saving = None, 0
    for row in problem['constraints']:
        rel = row.get('rel')
        if rel not in ('>=', '>', '<=', '<') or len(row['terms']) < 2:
            continue
        sign = 1 if rel.startswith('>') else -1
        lower = sign*row['rhs'] + (rel in ('>', '<'))
        if lower <= 0 or any(t['c'] != sign or sum(t['vars'].values()) != 1
                             for t in row['terms']):
            continue
        names = [next(iter(t['vars'])) for t in row['terms']]
        prices = {cost.get(v, 0) for v in names}
        if len(prices) != 1:
            continue
        price = prices.pop()
        upper = sum(problem['variables'][v]['ub'] for v in names)
        if lower <= upper and price*lower > saving:
            saving = price*lower
            best = row, names, price, lower, upper
    return best


def encode_excess(problem, encoding, name2idx, vpool, wcnf):
    """Compile sum(x) >= K as sum(x) - s = K. Charge only a*s in MaxSAT.

    Canonical variables start at zero. The unique binary excess s is internal
    to the formula, so the original domain and witness decoder stay unchanged.
    """
    from .constraints import _encode_pb_constraint

    match = _cost_bound(problem)
    if not match:
        return problem, [], 0
    row, names, price, lower, upper = match
    inputs, weights = [], []
    for v in names:
        q, end = name2idx[v], problem['variables'][v]['ub']
        if encoding == 'UNA':
            inputs.extend(vpool.id(f'x_{q}@{r}') for r in range(1, end+1))
            weights.extend([1]*end)
            continue
        bits = [vpool.id(f'x_{q}@{r}') if encoding == 'BIN' else vpool.id()
                for r in range(end.bit_length())]
        if encoding == 'OH':
            # Exactly one domain literal is true, so these implications fix every bit.
            for t in range(end+1):
                guard = -vpool.id(f'x_{q}@{t}')
                for r, bit in enumerate(bits):
                    wcnf.hard.append([guard, bit if t >> r & 1 else -bit])
        inputs.extend(bits)
        weights.extend(1 << r for r in range(len(bits)))

    excess = [vpool.id() for _ in range((upper-lower).bit_length())]
    powers = [1 << r for r in range(len(excess))]
    _encode_pb_constraint(inputs + excess, weights + [-w for w in powers], lower, '==',
                          vpool, wcnf.hard, force_adder=True)
    wcnf.nv = max(wcnf.nv, vpool.top)
    charged = set(names)
    keep = [t for t in problem['objective']['terms'] if charged.isdisjoint(t['vars'])]
    reduced = dict(problem, objective=dict(problem['objective'], terms=keep),
                   constraints=[c for c in problem['constraints'] if c is not row])
    return reduced, [(b, price*w) for b, w in zip(excess, powers)], price*lower


def encode_constraints(problem, encoding, name2idx, vpool, cfg=None, cutoff=None):
    from .constraints import encode_all_constraints, _interval_clauses

    use_map = cfg is not None and getattr(cfg, 'use_mapping_shift', False)
    lb_map = {vn: int(info.get('lb', 0))
              for vn, info in problem.get('variables', {}).items()} if use_map else {}

    global_cache = getattr(cfg, '_global_and_cache', None) if cfg else None
    deadline = getattr(cfg, 'encoding_deadline', 0.0) if cfg else 0.0

    use_decomp = (
        encoding == 'BIN' and
        cfg is not None and
        getattr(cfg, 'use_decomposition', False)
    )
    decomp_threshold = getattr(cfg, 'decomp_threshold', 3) if cfg else 3
    decomp_strategy = getattr(cfg, 'decomp_strategy', 'sequential') if cfg else 'sequential'
    decomp_shared = getattr(cfg, 'decomp_shared', True) if cfg else True

    decomposition_stats = {}
    clauses = encode_all_constraints(
        problem, name2idx, vpool, encoding, lb_map,
        and_cache=global_cache, deadline=deadline,
        use_decomp=use_decomp,
        decomp_threshold=decomp_threshold,
        decomp_strategy=decomp_strategy,
        decomp_shared=decomp_shared,
        decomposition_stats=decomposition_stats,
        interval_rows=getattr(cfg, "interval_rows", False)
    )

    # Add a cheap cutoff only when a direct interval table is available.
    # A full comparator on the expanded objective can dominate the encoding.
    if cutoff is not None:
        row = dict(terms=problem['objective']['terms'], rel='>=', rhs=cutoff)
        direct = _interval_clauses(row, problem, name2idx, vpool, encoding, deadline)
        if direct:
            clauses.extend(direct)
            decomposition_stats['objective_cut'] = True

    w = WCNF()
    w._decomposition_stats = decomposition_stats
    w.hard = clauses
    w.nv = max((abs(lit) for clause in clauses for lit in clause), default=0)

    return w


def _is_all_binary(problem):
    """Check whether every variable has domain {0,1}."""
    for info in problem.get('variables', {}).values():
        if int(info.get('lb', 0)) != 0 or int(info.get('ub', 0)) != 1:
            return False
    return True


def _encode_objective_binary_linear(problem, name2idx, vpool, encoding='BIN', and_cache=None):
    """Fast McCormick linearization for objectives over binary variables.
    Each quadratic term x_i*x_j is linearized via z <-> (x_i AND x_j).
    Works for BIN (x_q@0 = value), OH/UNA (x_q@1 = indicator for value 1)."""
    from .binary import product_literal

    w = WCNF()
    bit_idx = 0 if encoding == 'BIN' else 1
    cache = and_cache.setdefault('_lin_prod_cache', {}) if and_cache is not None else {}
    neg_soft_total = 0
    for term in problem.get('objective', {}).get('terms', []):
        c = int(term.get('c', 0))
        if not c:
            continue
        # A positive power of a Boolean variable equals the variable itself.
        lits = [vpool.id(f'x_{name2idx[name]}@{bit_idx}')
                for name, power in (term.get('vars') or {}).items() if int(power) > 0]
        if not lits:
            continue
        z = lits[0]
        for lit in lits[1:]:
            z = product_literal(z, lit, vpool, cache, w.append)
        w.append([z if c > 0 else -z], weight=abs(c))
        neg_soft_total += max(0, -c)

    if neg_soft_total > 0:
        w._neg_soft_total = neg_soft_total
    return w


def encode_objective(problem, encoding, name2idx, vpool, cfg=None):
    use_map = cfg is not None and getattr(cfg, 'use_mapping_shift', False)
    lb_map = {vn: int(info.get('lb', 0))
              for vn, info in problem.get('variables', {}).items()} if use_map else {}

    if _is_all_binary(problem):
        w = _encode_objective_binary_linear(
            problem, name2idx, vpool, encoding=encoding,
            and_cache=getattr(cfg, '_global_and_cache', None))
        w._binary_fastpath = True
        return w

    effective_encoding = encoding

    # Check if decomposition should be used (BIN only)
    use_decomp = (
        effective_encoding == 'BIN' and
        cfg is not None and
        getattr(cfg, 'use_decomposition', False)
    )
    decomp_threshold = getattr(cfg, 'decomp_threshold', 3) if cfg else 3

    if effective_encoding in ('OH', 'UNA'):
        from .indicators import indicator_objective
        deadline = getattr(cfg, 'encoding_deadline', 0.0)
        return indicator_objective(problem, name2idx, vpool, encoding, lb_map, deadline,
                                   merge=getattr(cfg, 'merge_products', False))

    elif effective_encoding == 'BIN':
        if use_decomp:
            from .binary import encode_objective_bin_with_decomposition
            return encode_objective_bin_with_decomposition(
                problem, name2idx, vpool,
                lb_map=lb_map,
                decomp_threshold=decomp_threshold,
                decomp_strategy=getattr(cfg, 'decomp_strategy', 'sequential'),
                decomp_exact=getattr(cfg, 'decomp_exact', True),
                decomp_shared=getattr(cfg, 'decomp_shared', True),
                external_and_cache=getattr(cfg, '_global_and_cache', None)
            )
        else:
            from .binary import encode_objective_bin
            global_cache = getattr(cfg, '_global_and_cache', None) if cfg else None
            return encode_objective_bin(problem, name2idx, vpool, lb_map=lb_map,
                                        external_and_cache=global_cache)

    raise EncodingDriverError(f"Unsupported encoding: {encoding}")


def _ensure_oh_structure(w, x_fn, q, ub, vpool):
    lits = [x_fn(q, r) for r in range(ub + 1)]
    for clause in CardEnc.equals(lits=lits, bound=1, vpool=vpool):
        w.append(clause)


def _ensure_una_structure(w, x_fn, q, ub):
    w.append([x_fn(q, 0)])
    for r in range(1, ub + 1):
        w.append([-x_fn(q, r), x_fn(q, r - 1)])


def _ensure_bin_structure(w, x_fn, q, ub):
    num_bits = max(1, ub.bit_length())
    bits = [x_fn(q, r) for r in range(num_bits)]
    w.extend(bound_clauses(bits, ub))
