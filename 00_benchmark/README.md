# Benchmark selection

The twelve manifests select **879 inputs**, comprising 729 optimization and 150 decision problems. Input files are stored outside the Git checkout, normally in `/scratch/scherif/NLIP/benchmarks`.

| Family / data directory | Selected | Format consumed | Scope |
|---|---:|---|---|
| qplib_fully_passed | 137 | QPLIB | Bounded quadratic integer optimization |
| diverse_sat | 108 | DIMACS CNF | DiverseSAT optimization constructed from the selected CNFs |
| smt_0_10 | 150 | SMT-LIB | Bounded nonlinear integer feasibility |
| mipo | 261 | JSON | Quartic objectives; three fixed repeats from each of 87 parameter groups |
| minlplib | 36 | JSON | 32 quadratic and four higher-degree bounded integer models |
| ckp_dks | 32 | JSON | Graph-structured cubic rewards, including one degenerate control |
| ckp_classical | 100 | JSON | Cubic knapsack objectives and linear capacity constraints |
| keeloq | 4 | JSON | Polynomial cryptanalytic optimization |
| aes | 6 | JSON | Polynomial cryptanalytic optimization |
| hadamard | 6 | JSON | Binary maximum-determinant models, orders 4–9 |
| vision | 9 | JSON | Quartic binary image models across three sizes and three structures |
| packing3d | 30 | JSON | Open-dimension rectangular packing, 20/40/60 boxes |

All selected mathematical variables have finite integer domains. JSON is the NLIPSat polynomial input format, not an external solver's native file. Rational coefficients remain exact. MINLPLib's `preprocess_scale_limit=10**30` is configured per family and inherited by both execution routes.

Selection prioritizes additional structure, variable domains and meaningful applications rather than raw instance counts. MINLPLib candidates known to duplicate QPLIB were excluded. MIPO's original 870 files may remain on disk; only the fixed 261-entry manifest is used. IMF and MCM are not included.

Packing uses integer coordinates, six orthogonal rotations, bounded container dimensions and pairwise separation selectors. Its objective is minimum container volume. The cubic volume lower bound is a redundant valid inequality; the main geometric relations are represented by linear constraints with binary selectors. These are not thirty independent types of essential higher-degree constraints. The 30 selected source groups cover three sizes, five shape classes and two constructions without counting paired source containers twice.

## Sources

- [QPLIB](https://qplib.zib.de/instances.html) and [MINLPLib](https://minlplib.org/).
- [MIPO source paper](https://optimization-online.org/wp-content/uploads/2013/11/4127.pdf).
- [Cubic Knapsack Problem Instances](https://data.mendeley.com/datasets/y28j8mgf8k/1), DOI 10.17632/y28j8mgf8k.1.
- [TASCA instances](https://iss.oy.ne.ro/Template-TASCA/Instances) for AES and related cryptanalytic models.
- [POLIP](https://polip.zib.de/) for Hadamard and [OptimalRML](https://github.com/merlresearch/OptimalRML) for Vision.
- [Egeblad–Pisinger packing data mirror](https://github.com/fontanf/packingsolver/tree/master/data/box_raw/egeblad2009) and [the 3D open-dimension packing model](https://optimization-online.org/wp-content/uploads/2024/04/paper_caor2023_odrpp_r0.pdf).

The collaborator data bundle `NLIP-benchmark-additions.tar.gz` contains the 223 selected JSON inputs in the eight new directories from MINLPLib through packing3d. It supplements the 656 selected inputs already present in the shared QPLIB, DiverseSAT, SMT and MIPO directories. It contains no code, environments or experiment results. See [MATRICS_EXPORT.md](../MATRICS_EXPORT.md) for placement.

## Validation status

Converted models have been checked against original expressions, geometry or available reference values as appropriate. All 30 packing BIN models and MILP reference-assignment checks passed, together with three representative BIN+D checks. Large-model checks needed up to about 7.88 GiB of process working memory; feasible reference assignments do not prove packing optimality. AES full-formula checks on MatriCS remain pending. This release contains experiment inputs and configuration, not formal performance results.

## BIN+D coverage

The formal BIN+D comparison covers 353 inputs: MIPO 159, SMT 150, MINLPLib 4, KeeLoq 4, AES 6 and packing 30. The 879 main inputs are unchanged.

MIPO uses `mipo_bin_d_list.txt`, selecting the 93 inputs on [-10,10] and 66 inputs on [-1,1]. MINLPLib uses `minlplib_bin_d_list.txt`: hmittelman, nvs04, nvs07 and nvs16. The other four families use their complete main manifests. The 102 Boolean MIPO objectives and CKP/Hadamard/Vision objectives keep their existing fast path without an additional D run.

The separate multiplication-node cache ablation covers MIPO 159 and SMT 150 only. It disables that cache, not every form of AND sharing. The encoder algorithms and auxiliary-definition policies are unchanged. Runtime decomposition statistics distinguish the configured scope from actual mechanism use; preprocessing outcomes and resource failures remain in the results.
