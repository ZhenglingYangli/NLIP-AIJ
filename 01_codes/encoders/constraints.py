#!/usr/bin/env python3

from typing import Dict, Any, List, Tuple
from pysat.formula import IDPool
from pysat.pb import EncType, PBEnc

from .indicators import _check_deadline, constraint_indicators
from .binary import encode_polynomial_bin, product_literal, should_decompose


def _bit_count_compat(x: int) -> int:
    if hasattr(int, "bit_count"):
        return int(x).bit_count()
    return bin(int(x)).count("1")


def _linearize_binary_quadratic_constraint(
    terms: List[Dict[str, Any]],
    variables: Dict[str, Dict[str, Any]],
    name2idx: Dict[str, int],
    vpool: IDPool,
    constr_idx: int,
    encoding: str = 'BIN',
    global_product_cache: Dict[Tuple[int, int], int] = None
) -> Tuple[bool, List[int], List[int], List[List[int]]]:
    """Validate the entire row before publishing products in the shared cache."""
    active = []
    for term in terms:
        names = [name for name, power in (term.get('vars') or {}).items() if int(power) > 0]
        if len(names) > 2:
            return False, [], [], []
        for name in names:
            info = variables.get(name)
            if not info or int(info.get('lb', 0)) != 0 or int(info.get('ub', 0)) != 1:
                return False, [], [], []
        weight = int(term.get('c', 0))
        if weight and names:
            active.append((names, weight))
    if not active:
        return False, [], [], []

    bit_idx = 0 if encoding == 'BIN' else 1
    pb_lits, pb_weights, hard_clauses = [], [], []
    cache = global_product_cache if global_product_cache is not None else {}
    for names, weight in active:
        lit = vpool.id(f'x_{name2idx[names[0]]}@{bit_idx}')
        if len(names) == 2:
            other = vpool.id(f'x_{name2idx[names[1]]}@{bit_idx}')
            lit = product_literal(lit, other, vpool, cache, hard_clauses.append)
        pb_lits.append(lit)
        pb_weights.append(weight)
    return True, pb_lits, pb_weights, hard_clauses


def _encode_polynomial_bin_mixed_decomp(
    terms: List[Dict[str, Any]],
    problem: Dict[str, Any],
    name2idx: Dict[str, int],
    vpool: IDPool,
    z_prefix: str,
    lb_map: Dict[str, int] = None,
    and_cache: Dict = None,
    decomp_threshold: int = 3,
    decomp_strategy: str = "sequential",
    decomp_cache=None
) -> Tuple[Dict, List[List[int]]]:
    from .decomposition import encode_term_decomp
    from .binary import encode_term_bin

    all_z_mapping = {}
    all_hard = []

    for t_idx, term in enumerate(terms):
        tv = term.get('vars', {}) or {}

        if should_decompose(tv, problem, decomp_threshold):
            z_map, hard = encode_term_decomp(
                term, problem, name2idx, vpool,
                f"{z_prefix}_decomp_t{t_idx}", lb_map,
                sense=0, strategy=decomp_strategy, cache=decomp_cache
            )
        else:
            z_map, hard, _ = encode_term_bin(
                term, problem, name2idx, vpool,
                f"{z_prefix}_t{t_idx}", lb_map,
                for_objective=False, and_cache=and_cache
            )

        for key, val in z_map.items():
            all_z_mapping[(t_idx, key)] = val
        all_hard.extend(hard)

    return all_z_mapping, all_hard


def encode_constraint(
    constraint: Dict[str, Any],
    problem: Dict[str, Any],
    name2idx: Dict[str, int],
    vpool: IDPool,
    encoding: str,
    constr_idx: int,
    lb_map: Dict[str, int] = None,
    and_cache: Dict = None,
    deadline: float = 0.0,
    use_decomp: bool = False,
    decomp_threshold: int = 3,
    decomp_strategy: str = "sequential",
    decomp_cache=None,
    prefer_bdd=False,
) -> List[List[int]]:
    # Support both 'terms'/'lhs' and 'rel'/'sense' field names
    terms = constraint.get('terms', constraint.get('lhs', []))
    rel = constraint.get('rel', constraint.get('sense', '<='))
    rhs = int(constraint.get('rhs', 0))

    if not terms:
        # A constant constraint must not disappear.  This is especially
        # important for a false branch produced while lowering SMT Boolean
        # structure: an empty clause disables that branch (or the formula).
        if rel == '<=':
            holds = 0 <= rhs
        elif rel == '<':
            holds = 0 < rhs
        elif rel == '>=':
            holds = 0 >= rhs
        elif rel == '>':
            holds = 0 > rhs
        elif rel in ('=', '=='):
            holds = 0 == rhs
        else:
            raise ValueError(f"Unknown relation: {rel}")
        return [] if holds else [[]]

    # Try binary quadratic linearization first (much more efficient for QBQ)
    variables = problem.get('variables', {}) or {}
    lin_prod_cache = None
    if isinstance(and_cache, dict):
        lin_prod_cache = and_cache.setdefault('_lin_prod_cache', {})
    success, lin_lits, lin_weights, lin_hard = _linearize_binary_quadratic_constraint(
        terms, variables, name2idx, vpool, constr_idx, encoding=encoding,
        global_product_cache=lin_prod_cache
    )
    if success and lin_lits:
        hard_clauses = lin_hard
        pb_lits = lin_lits
        pb_weights = lin_weights
        return _encode_pb_constraint(pb_lits, pb_weights, rhs, rel, vpool, hard_clauses,
                                     force_adder=False, deadline=deadline)

    if encoding in ('OH', 'UNA'):
        lits, weights, hard = constraint_indicators(
            terms, problem, name2idx, vpool, encoding, lb_map, deadline
        )
        return _encode_pb_constraint(lits, weights, rhs, rel, vpool, hard, deadline=deadline,
                                     force_adder=len(lits) > 10 and not prefer_bdd, prefer_bdd=prefer_bdd)

    z_prefix = f"z_{encoding.lower()}_constr{constr_idx}"
    if encoding == 'BIN' and use_decomp:
        z_mapping, hard_clauses = _encode_polynomial_bin_mixed_decomp(
            terms, problem, name2idx, vpool, z_prefix, lb_map,
            and_cache=and_cache,
            decomp_threshold=decomp_threshold,
            decomp_strategy=decomp_strategy,
            decomp_cache=decomp_cache
        )
    elif encoding == 'BIN':
        z_mapping, hard_clauses, _ = encode_polynomial_bin(
            terms, problem, name2idx, vpool, z_prefix, lb_map,
            external_and_cache=and_cache
        )
    else:
        raise ValueError(f"Unknown encoding: {encoding}")


    pb_lits = []
    pb_weights = []

    for _, (z_var, value) in z_mapping.items():
        val = int(value)
        if val != 0:
            pb_lits.append(z_var)
            pb_weights.append(val)


    return _encode_pb_constraint(pb_lits, pb_weights, rhs, rel, vpool, hard_clauses,
                                 deadline=deadline)


def _encode_pb_constraint(
    pb_lits: List[int],
    pb_weights: List[int],
    rhs: int,
    rel: str,
    vpool: IDPool,
    hard_clauses: List[List[int]],
    force_adder: bool = False,
    deadline: float = 0.0,
    prefer_bdd: bool = False,
) -> List[List[int]]:
    """Encode a pseudo-Boolean constraint into SAT clauses."""
    from math import gcd
    from functools import reduce

    _check_deadline(deadline)
    if rel not in ('<=', '<', '>=', '>', '=', '=='):
        raise ValueError(f"Unknown relation: {rel}")
    bound = rhs + (rel == '>') - (rel == '<')
    # With signed weights the possible sum lies in [min_sum, max_sum].
    min_sum = sum(w for w in pb_weights if w < 0)
    max_sum = sum(w for w in pb_weights if w > 0)
    if rel in ('<=', '<'):
        if bound >= max_sum:
            return hard_clauses
    elif rel in ('>=', '>'):
        if bound <= min_sum:
            return hard_clauses
    if not min_sum <= bound <= max_sum:
        hard_clauses.append([])
        return hard_clauses

    # Replace -w*x by w*(1-x)-w, then divide by the common factor.
    norm_lits = [lit if w >= 0 else -lit for lit, w in zip(pb_lits, pb_weights)]
    norm_weights = [abs(w) for w in pb_weights]
    norm_bound = bound - min_sum
    g = reduce(gcd, norm_weights, norm_bound)
    if g > 1:
        norm_weights = [w // g for w in norm_weights]
        norm_bound //= g

    # Avoid a potentially large BDD. Estimate adder cost only for wide weights.
    max_sum = sum(norm_weights)
    use_adder = force_adder or max_sum > 2**63 - 1
    if not use_adder and len(norm_lits) > 10:
        slack = min(norm_bound, max_sum - norm_bound)
        use_adder = len(norm_lits) * slack > 500_000
        if not use_adder and max_sum.bit_length() > 32:
            bits = sum(_bit_count_compat(w) for w in norm_weights)
            use_adder = (bits + len(norm_lits)) * max_sum.bit_length() > 200_000
    if use_adder:
        adder_clauses = _encode_pb_adder(norm_lits, norm_weights, norm_bound, rel, vpool)
        if adder_clauses is not None:
            hard_clauses.extend(adder_clauses)
            return hard_clauses

    # Long OH rows may expand into millions of clauses with automatic PB selection.
    # The adder guard above bounds the decision diagram's state estimate.
    encoder = EncType.bdd if prefer_bdd and len(norm_lits) > 10 else EncType.best
    make = PBEnc.leq if rel.startswith('<') else PBEnc.geq if rel.startswith('>') else PBEnc.equals
    cnf = make(lits=norm_lits, weights=norm_weights, bound=norm_bound, vpool=vpool, encoding=encoder)

    hard_clauses.extend(cnf.clauses)

    return hard_clauses


def _encode_pb_adder(
    lits: List[int],
    weights: List[int],
    bound: int,
    rel: str,
    vpool: IDPool
) -> List[List[int]]:

    if rel in ('<=', '<'):
        return _encode_pb_adder_leq(lits, weights, bound, vpool)
    elif rel in ('>=', '>'):
        flipped_lits = [-l for l in lits]
        new_bound = sum(weights) - bound
        if new_bound < 0:
            return [[]]
        return _encode_pb_adder_leq(flipped_lits, weights, new_bound, vpool)
    elif rel in ('=', '=='):
        # Share one exact sum and fix its output bits. Two independent
        # inequality circuits hide low-bit equalities from unit propagation.
        return _encode_pb_adder_leq(lits, weights, bound, vpool, exact=True)
    return None


def _encode_pb_adder_leq(
    lits: List[int],
    weights: List[int],
    bound: int,
    vpool: IDPool,
    exact: bool = False
) -> List[List[int]]:
    """Encode a weighted sum <= bound, or = bound when exact is true."""
    from .decomposition import _fa_clauses, _ha_clauses

    n = len(lits)
    if bound < 0:
        return [[]]
    if n == 0:
        return [] if not exact or bound == 0 else [[]]

    max_sum = sum(weights)
    if exact and bound > max_sum:
        return [[]]
    num_bits = max(1, max_sum.bit_length())
    clauses = []

    # Carry only goes to the next column. The sum of all weights bounds
    # the total bit mass, so no carry can leave the highest column.
    columns = [[] for _ in range(num_bits)]
    for lit, weight in zip(lits, weights):
        while weight:
            bit = weight & -weight
            columns[bit.bit_length() - 1].append(lit)
            weight -= bit
    for b, column in enumerate(columns):
        while len(column) >= 2:
            a, other = column.pop(), column.pop()
            prefix = f'_pb_{vpool.top}'
            if column:
                digit, carry, gates = _fa_clauses(a, other, column.pop(), vpool, prefix)
            else:
                digit, carry, gates = _ha_clauses(a, other, vpool, prefix)
            clauses.extend(gates)
            column.append(digit)
            columns[b + 1].append(carry)
    sum_bits = [(b, col[0] if col else None) for b, col in enumerate(columns)]

    if exact:
        for b, literal in sum_bits:
            target = (bound >> b) & 1
            if literal is None:
                if target:
                    return [[]]
            else:
                clauses.append([literal if target else -literal])
        return clauses

    # Binary comparator: enforce sum <= bound
    # active[b] = "sum[MSB..b+1] equals bound[MSB..b+1]" (still potentially equal)
    # When active and bound_b=0: sum_b must be 0
    # When active and bound_b=1: if sum_b=0, we go strictly lt (deactivate)
    #                             if sum_b=1, we stay active (equal so far)
    # When NOT active: we're already strictly lt, all bits are free

    sum_bit_map = {b: lit for b, lit in sum_bits if lit is not None}
    max_sum_bit = max((b for b, lit in sum_bits if lit is not None), default=-1)

    bound_msb = bound.bit_length() - 1 if bound > 0 else -1
    max_bit = max(max_sum_bit, bound_msb)

    if max_bit < 0:
        return clauses

    # active[MSB+1] = true (implicit)
    active = None  # None means "always active" (true)

    for b in range(max_bit, -1, -1):
        bound_bit = (bound >> b) & 1
        s_lit = sum_bit_map.get(b)

        if s_lit is None:
            if bound_bit == 1:
                # sum_b=0 < bound_b=1: go strictly lt -> deactivate
                active = None  # We are now guaranteed sum <= bound from here
                break  # No need to check lower bits
            # bound_bit=0, sum_bit=0: still equal, active unchanged
        else:
            if bound_bit == 0:
                # When active: sum_b must be 0
                if active is None:
                    clauses.append([-s_lit])
                else:
                    clauses.append([-s_lit, -active])
                # active remains the same (if sum_b forced to 0, still equal)
            else:
                # bound_bit=1: sum_b can be 0 or 1
                # new_active = active AND sum_b
                if active is None:
                    active = s_lit  # active = sum_b (if sum_b=1, still equal; if 0, lt)
                else:
                    new_active = vpool.id(f'_cmp_a_{vpool.top}_{b}')
                    # new_active = active AND sum_b
                    clauses.append([-new_active, active])
                    clauses.append([-new_active, s_lit])
                    clauses.append([new_active, -active, -s_lit])
                    active = new_active

    return clauses


def _interval_clauses(row, problem, name2idx, vpool, encoding, deadline):
    """Replace a small nonlinear inequality by guarded intervals on one variable.

    Each assignment to the other variables leaves a convex integer quadratic or
    a linear inequality. None requests the ordinary PB encoding, [] is true.
    """
    from itertools import product
    from math import prod
    from tools.arithmetic import bound_clauses
    from tools.projection import quadratic_interval

    rel = row.get('rel')
    if rel not in ('<=', '>=', '<', '>'):
        return None
    sign = 1 if rel.startswith('<') else -1
    terms = [(sign*t['c'], t['vars']) for t in row['terms']]
    if not any(sum(p.values()) > 1 for _, p in terms):
        return None
    names = sorted({v for _, p in terms for v in p})
    upper = {v: problem['variables'][v]['ub'] for v in names}
    # Restrict to small tables and constant nonnegative quadratic coefficients.
    for target in sorted(names, key=upper.get, reverse=True):
        if upper[target] > 1 and all(p.get(target, 0) <= 1 or (p == {target: 2} and c >= 0)
                                     for c, p in terms):
            break
    else:
        return None
    others = [v for v in names if v != target and upper[v]]
    count = prod(upper[v]+1 for v in others)
    if count > 8192 or (encoding == 'OH' and count*(upper[target]+1) > 100_000):
        return None

    def literal(v, i):
        return vpool.id(f'x_{name2idx[v]}@{i}')

    def mismatch(v, value):
        if encoding == 'OH':
            return [-literal(v, value)]
        if encoding == 'UNA':
            return ([-literal(v, value)] if value else []) + (
                [literal(v, value+1)] if value < upper[v] else [])
        return [(-1 if value >> i & 1 else 1)*literal(v, i)
                for i in range(upper[v].bit_length())]

    end = upper[target]
    bits = [literal(target, i) for i in range(end.bit_length())] if encoding == 'BIN' else []
    constant = -sign*row['rhs'] + (rel in ('<', '>'))
    clauses = []
    for index, values in enumerate(product(*(range(upper[v]+1) for v in others))):
        if index % 256 == 0:
            _check_deadline(deadline)
        point = dict(zip(others, values))
        coeff = [constant, 0, 0]
        for c, powers in terms:
            for v, k in powers.items():
                if v != target:
                    c *= point.get(v, 0)**k
            coeff[powers.get(target, 0)] += c
        lo, hi = quadratic_interval(coeff[2], coeff[1], coeff[0], 0, end)
        if lo == 0 and hi == end:
            continue
        guard = [lit for v in others for lit in mismatch(v, point[v])]
        if lo > hi:
            clauses.append(guard)
        elif encoding == 'OH':
            clauses.append(guard + [literal(target, i) for i in range(lo, hi+1)])
        elif encoding == 'UNA':
            if lo:
                clauses.append(guard + [literal(target, lo)])
            if hi < end:
                clauses.append(guard + [-literal(target, hi+1)])
        else:
            if hi < end:
                clauses.extend(guard+c for c in bound_clauses(bits, hi))
            if lo:
                complement = (1 << len(bits))-1-lo
                clauses.extend(guard+c for c in bound_clauses([-b for b in bits], complement))
    return clauses


def encode_all_constraints(
    problem: Dict[str, Any],
    name2idx: Dict[str, int],
    vpool: IDPool,
    encoding: str,
    lb_map: Dict[str, int] = None,
    and_cache: Dict = None,
    deadline: float = 0.0,
    use_decomp: bool = False,
    decomp_threshold: int = 3,
    decomp_strategy: str = "sequential",
    decomp_shared: bool = True,
    decomposition_stats: Dict = None,
    interval_rows: bool = False,
) -> List[List[int]]:
    all_clauses = []

    decomp_cache = None
    if use_decomp:
        from .decomposition import MulCache
        decomp_cache = MulCache(enabled=decomp_shared)

    for idx, constraint in enumerate(problem.get('constraints', [])):
        _check_deadline(deadline)
        disjunction = constraint.get('type') == 'disjunction'
        if interval_rows and not disjunction:
            direct = _interval_clauses(constraint, problem, name2idx, vpool, encoding, deadline)
            if direct is not None:
                all_clauses.extend(direct)
                if decomposition_stats is not None:
                    decomposition_stats['interval_rows'] = decomposition_stats.get('interval_rows', 0) + 1
                continue
        encode = _encode_disjunction if disjunction else encode_constraint
        options = {'prefer_bdd': True} if interval_rows and encoding == 'OH' and not disjunction else {}
        clauses = encode(
            constraint, problem, name2idx, vpool, encoding, idx, lb_map,
            and_cache=and_cache, deadline=deadline, use_decomp=use_decomp,
            decomp_threshold=decomp_threshold, decomp_strategy=decomp_strategy,
            decomp_cache=decomp_cache, **options)
        all_clauses.extend(clauses)

    if decomp_cache is not None:
        if decomposition_stats is not None:
            decomposition_stats.update(decomp_cache.statistics())
        if decomp_cache.requests:
            print(f"  [decomp-constraints] multiplication nodes: {decomp_cache.requests - decomp_cache.hits}, cache hits: {decomp_cache.hits}")

    return all_clauses


def _encode_disjunction(
    constraint: Dict[str, Any],
    problem: Dict[str, Any],
    name2idx: Dict[str, int],
    vpool: IDPool,
    encoding: str,
    constr_idx: int,
    lb_map: Dict[str, int] = None,
    and_cache: Dict = None,
    deadline: float = 0.0,
    use_decomp: bool = False,
    decomp_threshold: int = 3,
    decomp_strategy: str = "sequential",
    decomp_cache=None
) -> List[List[int]]:
    """Encode a disjunction of conjunctive polynomial branches.

    ``disjuncts`` has the exact DNF shape ``[[atom, ...], [atom, ...]]``.
    One indicator is introduced per branch.  If an indicator is selected,
    every clause of every atom in that branch is enforced; at least one
    branch indicator must be selected.  Reverse implications are unnecessary
    because the indicators are existential auxiliaries.
    """
    branches = constraint.get('disjuncts', []) or []
    if not branches:
        return [[]]

    all_clauses: List[List[int]] = []
    indicator_lits: List[int] = []

    for branch_idx, branch in enumerate(branches):
        indicator = vpool.id(f'_disj_{constr_idx}_{branch_idx}')
        indicator_lits.append(indicator)

        # All definitions used by a branch must be active with that branch.
        branch_and_cache = {}
        branch_decomp_cache = None
        if decomp_cache is not None:
            from .decomposition import MulCache
            branch_decomp_cache = MulCache(enabled=decomp_cache.enabled)
        for atom_idx, atom in enumerate(branch):
            if atom.get('type') == 'disjunction':
                raise ValueError("nested disjunction must be lowered before encoding")
            sub_clauses = encode_constraint(
                atom, problem, name2idx, vpool, encoding,
                f'd{constr_idx}_b{branch_idx}_a{atom_idx}', lb_map,
                and_cache=branch_and_cache, deadline=deadline,
                use_decomp=use_decomp,
                decomp_threshold=decomp_threshold,
                decomp_strategy=decomp_strategy,
                decomp_cache=branch_decomp_cache
            )
            for clause in sub_clauses:
                all_clauses.append([-indicator] + clause)

        if branch_decomp_cache is not None:
            decomp_cache.requests += branch_decomp_cache.requests
            decomp_cache.hits += branch_decomp_cache.hits
            decomp_cache.terms += branch_decomp_cache.terms

    all_clauses.append(indicator_lits)
    return all_clauses
