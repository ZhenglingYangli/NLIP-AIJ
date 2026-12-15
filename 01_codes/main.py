import argparse
import time
import sys
import os

_CODES_DIR = os.path.dirname(os.path.abspath(__file__))
if _CODES_DIR not in sys.path:
    sys.path.insert(0, _CODES_DIR)

from solver.solve import build_and_solve, build_wcnf, EncodingTimeoutError, _write_wcnf
from solver.config import EncodingConfig, MAINLINE_SOLVER, OPTIMIZED_SOLVER, mainline_config, optimized_config
from tools.inputs import load_problem
from tools.verify import format_verification_report


PRESETS = {"mainline": (mainline_config, MAINLINE_SOLVER),
           "optimized": (optimized_config, OPTIMIZED_SOLVER)}


def format_result(result, problem_name, time_read, time_total):
    encoding_str = result['encoding']
    if result.get('use_decomposition'):
        encoding_str += "+DECOMP"

    status = result.get('solver_status', 'UNKNOWN')

    timings = result.get('timings', {})
    time_encode = timings.get('build_total', 0.0)
    time_solve = timings.get('solve', 0.0)

    opt_display = result['objective_value'] if status in ('OPTIMAL', 'FEASIBLE') else 'N/A'

    return (
        f">>> Benchmark {problem_name} "
        f"Encoding {encoding_str} "
        f"Solver {result['solver']} "
        f"Status {status} "
        f"OPT {opt_display} "
        f"Cost {result['maxsat_cost']} "
        f"Vars {result['num_variables']} "
        f"Hard {result['num_hard_clauses']} "
        f"Soft {result['num_soft_clauses']} "
        f"TopW {result['top_weight']} "
        f"TimeRead {time_read:.3f} "
        f"TimeEncode {time_encode:.3f} "
        f"TimeSolve {time_solve:.3f} "
        f"TimeTotal {time_total:.3f} "
        f"TimeVerify {timings.get('verify', 0.0):.3f} "
        f"OPTExact {result.get('objective_value_exact') if status in ('OPTIMAL', 'FEASIBLE') else 'N/A'}"
    )


def print_verbose(result, problem):
    print("\n" + "=" * 60)
    print("Solving Result Details")
    print("=" * 60)

    print("\n Encoding Statistics:")
    encoding_str = result['encoding']
    if result.get('use_decomposition'):
        encoding_str += " + Order Decomposition"
    print(f"  Encoding: {encoding_str}")
    print(f"  Variables: {result['num_variables']}")
    print(f"  Hard clauses: {result['num_hard_clauses']}")
    print(f"  Soft clauses: {result['num_soft_clauses']}")
    print(f"  Top weight: {result['top_weight']}")

    print("\n Solving Result:")
    print(f"  Solver: {result['solver']}")
    print(f"  Objective value: {result['objective_value']}")
    print(f"  MaxSAT cost: {result['maxsat_cost']}")
    print(f"  Total soft weight: {result['total_soft_weight']}")

    if 'timings' in result:
        print("\n Timing Statistics:")
        timings = result['timings']
        if 'preprocess' in timings:
            print(f"  Preprocessing: {timings['preprocess']*1000:.2f} ms")
        if 'domain_constraints' in timings:
            print(f"  Domain constraints: {timings['domain_constraints']*1000:.2f} ms")
        if 'problem_constraints' in timings:
            print(f"  Problem constraints: {timings['problem_constraints']*1000:.2f} ms")
        if 'objective_encoding' in timings:
            print(f"  Objective encoding: {timings['objective_encoding']*1000:.2f} ms")
        if 'build_total' in timings:
            print(f"  Build total: {timings['build_total']*1000:.2f} ms")
        if 'solve' in timings:
            print(f"  Solve time: {timings['solve']*1000:.2f} ms")
        if 'total' in timings:
            print(f"  Total time: {timings['total']*1000:.2f} ms")

    if 'assignment' in result and result['assignment']:
        print("\n Assignment:")
        print(f"  (assignment vector length: {len(result['assignment'])})")


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(
        description="NLIP to MaxSAT: convert nonlinear integer programming to MaxSAT and solve",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py problem.json --preset mainline  # adopted BIN+D + RC2
  python main.py problem.json                    # solve with default settings
  python main.py problem.json -e UNA             # use UNA encoding
  python main.py problem.json -e BIN -s MAXHS    # use BIN encoding + MaxHS solver
  python main.py problem.json -e BIN --decomp    # use BIN encoding + Order Decomposition
  python main.py problem.json -o out.wcnf        # save WCNF file
  python main.py problem.json -v                 # verbose output
  python main.py formula.cnf --k 2 -e BIN        # Diverse-SAT: 2 models, BIN encoding

Encoding:
  OH  - One-Hot encoding (default, general-purpose)
  UNA - Unary encoding (good for 2D, smaller soft weights)
  BIN - Binary encoding (fewest variables)

Optimization:
  --decomp              use Order Decomposition for high-degree terms (BIN only)
  --decomp-strategy     sequential (default) or binary_tree decomposition
  --decomp-relaxed      use relaxed Mul sense (default: exact per paper)
  --no-decomp-shared    disable shared substructure cache (paper Figure 3c)
  --no-weight-gcd       disable soft weight GCD normalization

Solvers:
  RC2      - PySAT built-in solver (default)
  MAXHS    - MaxHS solver (ILP-based)
  WMAXCDCL - WMaxCDCL solver (Branch-and-Bound)
  OPENWBO  - OpenWBO solver (SAT-based)
        """
    )

    parser.add_argument(
        "input",
        help="input problem file (JSON, QPLIB, SMT2, or CNF format)"
    )

    parser.add_argument(
        "--preset",
        choices=PRESETS,
        help="mainline uses BIN+D with RC2, optimized uses bounds, intervals and excess cost with WMaxCDCL"
    )

    parser.add_argument(
        "-e", "--encoding",
        choices=["OH", "UNA", "BIN"],
        default=None,
        help="encoding method (default: OH)"
    )

    parser.add_argument(
        "--decomp",
        action="store_true",
        help="enable Order Decomposition for high-degree terms (BIN only)"
    )

    parser.add_argument(
        "--decomp-threshold",
        type=int,
        default=None,
        help="minimum degree to trigger decomposition (default: 3)"
    )

    parser.add_argument(
        "--decomp-strategy",
        choices=["sequential", "binary_tree"],
        default=None,
        help="decomposition strategy: sequential (paper §4 SD) or binary_tree (paper Figure 3b)"
    )

    parser.add_argument(
        "--decomp-relaxed",
        action="store_true",
        help="use relaxed sense in Mul (faster but less precise; default: exact per paper)"
    )

    parser.add_argument(
        "--no-decomp-shared",
        action="store_true",
        help="disable shared substructure cache (paper Figure 3c)"
    )

    parser.add_argument(
        "--no-weight-gcd",
        action="store_true",
        help="disable soft weight GCD normalization"
    )

    parser.add_argument(
        "-s", "--solver",
        choices=["RC2", "MAXHS", "WMAXCDCL", "OPENWBO", "UWRMAXSAT", "EVALMAXRES", "NONE"],
        default=None,
        help="solver backend (default: RC2). Use NONE to only generate WCNF."
    )

    parser.add_argument(
        "-o", "--output",
        help="save WCNF file to specified path"
    )

    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="verbose output mode"
    )

    parser.add_argument(
        "--no-preprocess",
        action="store_true",
        help="disable optional bound propagation and probing; exact normalization remains enabled"
    )

    parser.add_argument(
        "--verify",
        action="store_true",
        help="print the original-problem verification report (verification is always performed)"
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        help="wall budget in seconds (use process supervision for strict in-process limits)"
    )

    parser.add_argument(
        "--k",
        type=int,
        default=None,
        help="Diverse-SAT: number of diverse models (k >= 2). "
             "Only applies to .cnf inputs; triggers quadratic objective modeling."
    )

    parser.add_argument('--scale-limit', type=int, metavar='N',
                        help='set the exact integerization scale limit (default 1000000)')
    parser.add_argument('--project-bounds', action='store_true',
                        help='project polynomial bounds using constraints and a verified incumbent')
    parser.add_argument('--interval-rows', action='store_true',
                        help='encode small nonlinear inequalities as conditional intervals')
    parser.add_argument('--excess-cost', action='store_true',
                        help='charge only the excess above a lower bound on an equal-cost sum')
    parser.add_argument('--merge-products', action='store_true',
                        help='combine identical OH or UNA objective products before encoding')
    parser.add_argument('--harden-overflow', action='store_true',
                        help='try exact hardening only if external weights overflow (-o saves the original)')
    args = parser.parse_args(argv)
    factory, backend = PRESETS.get(args.preset, (EncodingConfig, MAINLINE_SOLVER))
    cfg = factory()
    if args.preset:
        # A named research configuration must not silently become another method.
        expected = {
            "encoding": cfg.encoding,
            "solver": backend,
            "decomp_threshold": cfg.decomp_threshold,
            "decomp_strategy": cfg.decomp_strategy,
        }
        for name, value in expected.items():
            supplied = getattr(args, name)
            if supplied is not None and supplied != value:
                parser.error(f"--preset {args.preset} requires {name.replace('_', '-')}={value}")
        for name in ("decomp_relaxed", "no_decomp_shared", "no_weight_gcd", "no_preprocess"):
            if getattr(args, name):
                parser.error(f"--preset {args.preset} conflicts with --{name.replace('_', '-')}")
        for name in ("project_bounds", "interval_rows", "excess_cost", "harden_overflow"):
            if getattr(args, name) and not getattr(cfg, name):
                parser.error(f"--preset {args.preset} conflicts with --{name.replace('_', '-')}")
            setattr(args, name, getattr(cfg, name))
        args.decomp = cfg.use_decomposition
    args.encoding = args.encoding or cfg.encoding
    args.solver = args.solver or backend
    if args.decomp_threshold is None:
        args.decomp_threshold = cfg.decomp_threshold
    args.decomp_strategy = args.decomp_strategy or cfg.decomp_strategy
    if args.scale_limit is not None and args.scale_limit < 1:
        parser.error('--scale-limit must be positive')
    if args.project_bounds and args.no_preprocess:
        parser.error('--project-bounds requires preprocessing')
    if args.merge_products and args.encoding == 'BIN':
        parser.error('--merge-products applies only to OH and UNA')
    if args.harden_overflow and args.solver in ('NONE', 'RC2'):
        parser.error('--harden-overflow requires an external MaxSAT solver')
    if args.solver == 'NONE' and not args.output:
        parser.error('solver NONE requires --output')
    return args


def config_from_arguments(args):
    cfg = PRESETS[args.preset][0]() if args.preset else EncodingConfig()
    if args.scale_limit is not None:
        cfg.preprocess_scale_limit = args.scale_limit
    if args.preset:
        return cfg
    cfg.encoding = args.encoding
    cfg.enable_preprocess = not args.no_preprocess
    cfg.use_decomposition = args.decomp
    cfg.decomp_threshold = args.decomp_threshold
    cfg.decomp_strategy = args.decomp_strategy
    cfg.decomp_exact = not args.decomp_relaxed
    cfg.decomp_shared = not args.no_decomp_shared
    cfg.harden_overflow = args.harden_overflow
    cfg.merge_products = args.merge_products
    cfg.project_bounds = args.project_bounds
    cfg.interval_rows = args.interval_rows
    cfg.excess_cost = args.excess_cost
    cfg.weight_gcd_normalize = not args.no_weight_gcd
    return cfg


def main(argv=None):
    args = parse_arguments(argv)

    problem_name = os.path.basename(args.input)
    t_start = time.time()

    if not os.path.exists(args.input):
        print(f"Error: file not found - {args.input}", file=sys.stderr)
        print(f"\n>>> Benchmark {problem_name} "
              f"Encoding {args.encoding} Solver {args.solver} "
              f"Status ERROR OPT N/A TimeTotal 0.000")
        return 1

    if args.verbose:
        print(f"Loading problem file: {args.input}")

    try:
        problem = load_problem(args.input, k=args.k)
    except Exception as e:
        print(f"Error: failed to parse problem file - {e}", file=sys.stderr)
        time_total = time.time() - t_start
        print(f"\n>>> Benchmark {problem_name} "
              f"Encoding {args.encoding} Solver {args.solver} "
              f"Status ERROR OPT N/A TimeTotal {time_total:.3f}")
        return 1
    time_read = time.time() - t_start

    if args.verbose:
        print(f"  Variables: {len(problem.get('variables', {}))}")
        print(f"  Constraints: {len(problem.get('constraints', []))}")
        print(f"  Objective terms: {len(problem.get('objective', {}).get('terms', []))}")

    cfg = config_from_arguments(args)
    if args.timeout:
        total_timeout = int(args.timeout)
        cfg.solve_deadline = t_start + total_timeout
        now = time.time()
        elapsed = now - t_start
        remaining = max(0.0, total_timeout - elapsed)
        # Allocate a conservative budget to encoding (PBEnc may be non-interruptible),
        # but keep most time for the MaxSAT solver to reduce TIMEOUTs.
        encoding_budget = min(1800.0, max(30.0, remaining * 0.25))
        # Ensure we keep some time for solving.
        if remaining - encoding_budget < 30.0:
            encoding_budget = max(0.0, remaining - 30.0)
        cfg.encoding_deadline = now + (encoding_budget or remaining)

    if args.decomp and args.encoding != "BIN":
        print(f"Warning: --decomp only works with BIN encoding, "
              f"current is {args.encoding}, ignoring", file=sys.stderr)
        cfg.use_decomposition = False


    if args.verbose:
        enc_desc = args.encoding
        if cfg.use_decomposition:
            enc_desc += (f" + Decomposition(threshold={cfg.decomp_threshold}, "
                         f"strategy={cfg.decomp_strategy}, "
                         f"exact={cfg.decomp_exact}, shared={cfg.decomp_shared})")
        opts = []
        if cfg.weight_gcd_normalize:
            opts.append("weight-GCD")
        if opts:
            enc_desc += f" [{', '.join(opts)}]"
        print(f"\nEncoding and solving (encoding: {enc_desc}, solver: {args.solver})...")

    try:
        if args.output and args.solver == "NONE":
            if args.verbose:
                print(f"\nBuilding WCNF ({args.encoding} encoding)...")
            wcnf, name2idx, _vpool = build_wcnf(problem, args.encoding, cfg)
            _write_wcnf(wcnf, args.output)
            print(f"WCNF saved to: {args.output}")
            return 0
        result = build_and_solve(problem, args.encoding, cfg, solver=args.solver, output_path=args.output)
    except EncodingTimeoutError as e:
        time_total = time.time() - t_start
        print(f"  [encoding-timeout] {e}", file=sys.stderr)
        enc_str = args.encoding
        if cfg.use_decomposition:
            enc_str += "+DECOMP"
        print(f"\n>>> Benchmark {problem_name} "
              f"Encoding {enc_str} Solver {args.solver} "
              f"Status TIMEOUT OPT N/A TimeTotal {time_total:.3f}")
        return 1
    except Exception as e:
        print(f"Error: solving failed - {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        time_total = time.time() - t_start
        print(f"\n>>> Benchmark {problem_name} "
              f"Encoding {args.encoding} Solver {args.solver} "
              f"Status ERROR OPT N/A TimeTotal {time_total:.3f}")
        return 1
    time_total = time.time() - t_start - result.get('timings', {}).get('verify', 0)

    if args.verbose:
        print_verbose(result, problem)

    if args.verify or result.get('solver_status') == 'INVALID':
        if args.verbose:
            print("\nVerifying solving result...")
        report = result.get('verification')
        if report is not None:
            print('\n' + format_verification_report(report))

    projection = result['encoding_stats'].get('projection')
    if projection:
        sizes = [str(projection[k]) for k in ('before', 'after_constraints', 'after_objective',
                                              'after_linear') if k in projection]
        print("  [domain sizes]", " -> ".join(sizes), f"(incumbent={projection['incumbent']})")
        for key in ('relaxation_bound', 'component_bound', 'ellipsoid_points',
                    'supported_points', 'aggregate_rows'):
            if key in projection:
                print(f"  [{key}]", projection[key])
    if args.interval_rows:
        print("  [interval rows]", result['encoding_stats']['constraints'].get('interval_rows', 0))
        if result['encoding_stats']['constraints'].get('objective_cut'):
            print("  [interval objective cutoff] active")
    excess = result['encoding_stats'].get('excess')
    if excess:
        print("  [excess cost]", excess['fixed_cost'], "scaled units fixed,", excess['bits'], "bits")
    hardening = result['encoding_stats'].get('hardening')
    if hardening:
        print(f"  [hardening] upper={hardening['upper']} hardened={hardening['hardened']} top={hardening['top']}")
    if result.get('error'):
        print(result['error'], file=sys.stderr)
    print("\n" + format_result(result, problem_name, time_read, time_total))

    return 1 if result.get('solver_status') in ('INVALID', 'UNSUPPORTED') else 0


if __name__ == "__main__":
    sys.exit(main())
