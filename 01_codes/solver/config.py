import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

_SOLVER_DIR = str(Path(os.environ.get("NLIP_SOFTWARE",
    "/users/scherif/ComputeSpace/solvers")) / "bin")


def external_weight_issue(top, backend):
    """Use the published solver limits for classic WCNF after exact scaling."""
    if top >= 1 << 63:
        return 'legacy WCNF top exceeds signed 64-bit range'
    if backend == 'MAXHS' and top - 1 > 1 << 53:
        return 'MaxHS/SCIP cannot guarantee exact double sums above 2^53'
    return None


@dataclass
class EncodingConfig:
    """Configuration for the NLIPSat encoding and solving pipeline.

    All fields have sensible defaults and can be overridden at construction
    time, e.g. ``EncodingConfig(use_decomposition=True, decomp_threshold=4)``.

    Attributes
    ----------
    encoding : str
        Default encoding name (``"OH"``, ``"UNA"``, ``"BIN"``).
    use_decomposition : bool
        Enable order decomposition for high-degree terms in BIN encoding.
    decomp_threshold : int
        Minimum polynomial degree that triggers decomposition.
    decomp_strategy : str
        Decomposition strategy (``"sequential"`` or ``"binary_tree"``).
    decomp_exact : bool
        Use exact multiplication semantics (*False* = relaxed).
    decomp_shared : bool
        Enable shared substructure caching across terms.
    weight_gcd_normalize : bool
        Divide all soft weights by their GCD (improves core-guided solving).
    save_wcnf : bool
        Whether to persist the generated WCNF file.
    workdir : str
        Working directory for temporary files (default: system temp dir,
        override via ``NLIP_WORKDIR`` env var).
    maxhs_path, wmaxcdcl_path, openwbo_path : str
        Paths to external MaxSAT solver binaries (override via
        ``NLIP_MAXHS``, ``NLIP_WMAXCDCL``, ``NLIP_OPENWBO`` env vars).
    external_solver_timeout : int
        Timeout in seconds for external solvers (0 = no timeout).
    enable_preprocess : bool
        Enable optional linear bound propagation and monotonic objective probing.
        Variable shifting and exact normalization always preserve input semantics.
    project_bounds : bool
        Filter domains using polynomial rows and a verified objective cutoff.
    interval_rows : bool
        Compile small inequalities as conditional intervals, including the
        cutoff when projection has found a feasible point.
    excess_cost : bool
        Encode only the excess over a certified bound on an equal-cost sum.
    preprocess_integerize : bool
        Convert fractional coefficients to integers during preprocessing.
    preprocess_scale_limit : int
        Maximum scaling factor allowed during integerization.
    use_mapping_shift : bool
        Use mapping *y = x − lb* during encoding (OH/UNA/BIN).
    encoding_deadline : float
        Absolute ``time.time()`` deadline for the encoding phase
        (0 = no deadline).
    """

    encoding: str = "OH"

    use_decomposition: bool = False
    decomp_threshold: int = 3
    decomp_strategy: str = "sequential"
    decomp_exact: bool = True
    decomp_shared: bool = True

    weight_gcd_normalize: bool = True

    save_wcnf: bool = True
    workdir: str = os.environ.get("NLIP_WORKDIR", tempfile.gettempdir())

    maxhs_path: str = os.environ.get("NLIP_MAXHS", os.path.join(_SOLVER_DIR, "maxhs"))
    wmaxcdcl_path: str = os.environ.get("NLIP_WMAXCDCL", os.path.join(_SOLVER_DIR, "wmaxcdcl_static"))
    openwbo_path: str = os.environ.get("NLIP_OPENWBO", os.path.join(_SOLVER_DIR, "openwbo"))
    uwrmaxsat_path: str = os.environ.get("NLIP_UWRMAXSAT", os.path.join(_SOLVER_DIR, "uwrmaxsat"))
    evalmaxres_path: str = os.environ.get("NLIP_EVALMAXRES", os.path.join(_SOLVER_DIR, "EvalMaxSAT"))
    external_solver_args: dict = field(default_factory=dict)
    external_solver_timeout: int = 0
    solve_deadline: float = 0.0  # Absolute CLI wall deadline including parsing and encoding.

    enable_preprocess: bool = True
    preprocess_integerize: bool = True
    preprocess_scale_limit: int = 1000000

    use_mapping_shift: bool = False

    encoding_deadline: float = 0.0
    harden_overflow: bool = False  # Bound the cost before rejecting external weights.
    merge_products: bool = False  # Combine repeated OH/UNA objective products.
    project_bounds: bool = False  # Tighten integer domains before encoding.
    interval_rows: bool = False   # Compile small inequalities as conditional intervals.
    excess_cost: bool = False


MAINLINE_SOLVER = "RC2"
MAINLINE_OPTIONS = {
    "encoding": "BIN",
    "use_decomposition": True,
    "decomp_threshold": 3,
    "decomp_strategy": "sequential",
    "decomp_exact": True,
    "decomp_shared": True,
    "weight_gcd_normalize": True,
    "enable_preprocess": True,
}

OPTIMIZED_SOLVER = "WMAXCDCL"
OPTIMIZED_OPTIONS = dict(MAINLINE_OPTIONS, project_bounds=True, interval_rows=True,
                         excess_cost=True, harden_overflow=True)


def optimized_config():
    """Return the frozen BIN+D options used by the optimized WMaxCDCL runs."""
    return EncodingConfig(**OPTIMIZED_OPTIONS)


def mainline_config():
    """Return the adopted complete BIN+D configuration.

    A fresh object is returned so callers can set operational limits without
    changing the shared preset. Matrix experiments may select another solver
    separately while reusing the same BIN+D encoding configuration.
    """
    return EncodingConfig(**MAINLINE_OPTIONS)
