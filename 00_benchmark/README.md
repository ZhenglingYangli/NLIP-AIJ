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

This is a mechanism-scope assessment, not a new performance result or a matrix change. The current formal matrix still enables BIN+D for MIPO and SMT only.

- **MIPO**: the 159 selected multivalued-integer inputs are decomposition candidates. The 102 purely binary inputs use the binary objective fast path, so enabling D does not change their objective encoding.
- **SMT**: the 150 selected bounded polynomial decision inputs retain the existing BIN+D comparison.
- **Additional candidates, 44 inputs**: all 30 packing models, four KeeLoq models, six AES models, and MINLPLib `hmittelman`, `nvs04`, `nvs07`, `nvs16`. The binary `hmittelman`, KeeLoq and AES inputs qualify through their nonlinear constraints, not through the binary objective fast path.
- **No additional D route found**: QPLIB, DiverseSAT, the other 32 selected MINLPLib models, CKP-DKS, Classical CKP, Hadamard and Vision. The four nonbinary QPLIB models and all 36 selected MINLPLib models were inspected after the current preprocessing; wide original bounds did not cause the quadratic models to trigger D after that step. The pure-binary objective families use their existing fast path.

The 44 additional candidates have not been added to the formal matrix or the shared/unshared ablation. Activating them would require updating the method lists and the complete AES check to cover the added D formulas. Existing conversion correctness evidence was reused; this assessment did not rerun large encodings.
