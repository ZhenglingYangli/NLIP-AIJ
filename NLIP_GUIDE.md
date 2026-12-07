# NLIP-AIJ 实验方案与运行步骤

> 2026.12.07　代码仓库为 [NLIP-AIJ](https://github.com/ZhenglingYangli/NLIP-AIJ)

## 一、实验方案

### 1. 实验范围

正式清单已接入十二类数据，共 **879 个输入，729 个优化、150 个判定**。求解核心仍采用 Toolkit 和 AIJ 已有 Wallace-tree 乘法实现。主批为 **197 个配置、14,337 次运行**。

| 数据族 | 输入数 | 编码与后端 | 基线 | 配置数 | 运行数 |
|---|---:|---|---|---:|---:|
| QPLIB | 137 | OH／UNA／BIN × 四个MaxSAT后端 | 五个优化基线 | 17 | 2,329 |
| DiverseSAT | 108 | 同上 | 同上 | 17 | 1,836 |
| MIPO | 261 | OH／UNA／BIN／BIN+D × 四个MaxSAT后端 | 同上 | 21 | 5,481 |
| 有界SMT | 150 | OH／UNA／BIN／BIN+D × CaDiCaL | Z3、cvc5 | 6 | 900 |
| MINLPLib | 36 | OH／UNA／BIN × 四个MaxSAT后端 | 五个优化基线 | 17 | 612 |
| CKP–DKS | 32 | 同上 | 同上 | 17 | 544 |
| Classical CKP | 100 | 同上 | 同上 | 17 | 1,700 |
| KeeLoq | 4 | 同上 | 同上 | 17 | 68 |
| AES | 6 | 同上 | 同上 | 17 | 102 |
| Hadamard | 6 | 同上 | 同上 | 17 | 102 |
| Vision | 9 | 同上 | 同上 | 17 | 153 |
| 三维开放尺寸装箱 | 30 | 同上 | 同上 | 17 | 510 |
| **合计** | **879** | | | **197** | **14,337** |

四个MaxSAT后端为MaxHS、WMaxCDCL、UWrMaxSAT、EvalMaxRes。五个优化基线为SCIP-native、SCIP-MILP、Z3、CP-SAT、Gurobi。共享消融仍为MIPO／WMaxCDCL和SMT／CaDiCaL两配置，共411次；主批与消融合计14,748次。

MIPO原始870个文件保留，清单只取261个。新家族均读取外部JSON，目录名为 `minlplib`、`ckp_dks`、`ckp_classical`、`keeloq`、`aes`、`hadamard`、`vision`、`packing3d`，放在 `NLIP_BENCHMARK_ROOT` 下。MINLPLib的精确缩放上限由 `config.json` 的家族设置传入运行器及独立导出器，操作者不必另改核心代码。

当前矩阵的 BIN+D 与共享消融仍只在 MIPO 和 SMT 运行。结构核对确认另有44个适合增加BIN+D对照的输入，名单与依据见 [数据说明](00_benchmark/README.md)。这些候选尚未自动加入当前矩阵，当前任务总数保持不变。配置随源码发布。独立转换及AES检查见 [MatriCS转换步骤](MATRICS_EXPORT.md)。AES完整编码仍待在MatriCS执行，发布源码不表示该检查已经完成。普通pilot仍用四个固定真实输入检查63个代表性配置，不将大型AES最优化作为60秒环境检查的通过条件。完整新矩阵尚未产生正式性能结果。

### 2. 输入与计时

本轮从原始问题输入开始运行，解析、预处理、编码或建模以及求解均计入 **3,600 秒**预算。验解另给 120 秒，外围总上限为 4,000 秒。每次运行保存状态、原问题验解结果、编码规模和分阶段计时。

MIPO 使用作者原始 TXT 转换得到的 JSON，已有完整 JSON 直接复用。NLIP 的编码成本属于测量范围，不能照搬 DiverseSAT 导入旧 WCNF 后仅重跑求解器的流程。

若另用独立工具提前转换，仍须从 3,600 秒扣除转换时间后再求解，并保留恢复信息供原问题验解。独立工具的 `solve_instance.py` 已实现剩余预算求解和原问题验解，支持交给已有外层脚本调度。调用方式见 [单实例交接](MATRICS_EXPORT.md#7-交给外层测试脚本的单实例入口)，本手册的端到端入口继续保留。

### 3. 程序版本和启动参数

下表为**当前 NLIP 仓库已实现的调用配置**。外部程序路径由脚本配置区指定，程序在参数后追加实例文件路径；Python 基线使用 `AIJ_PYTHON` 所指环境。

| 程序 | 版本／模式 | 脚本中的路径变量 | 当前启动参数或关键设置 |
|---|---|---|---|
| MaxHS | ASchidler/MaxHS `b1e21b67cfe8ac2fd6b2dfb4b2b6b74eb3585740`，SCIP 10.1.0 构建 | `NLIP_MAXHS` | `-printSoln -printSoln-old-format -optimizer=scip -optimizer-threads=1 -no-lp-harden-reduced` |
| WMaxCDCL | MSE2026 独立 `wmaxcdcl_static` | `NLIP_WMAXCDCL` | `-verb=0 -rnd-seed=91648253` |
| UWrMaxSAT | 2.0.6，MaxPre 与顺序 SCIP 阶段 | `NLIP_UWRMAXSAT` | `-no-bin -no-sat -no-par -maxpre-time=60 -scip-cpu=900 -scip-cpu-add=400 -m -bm` |
| EvalMaxRes | MSE2026，程序名 `EvalMaxSAT` | `NLIP_EVALMAXRES`、`NLIP_EVALMAXRES_HELPER` | `--noSaveCores --noSimplify --path_anytime_solver` 后接同包 `nuwls` 路径 |
| CaDiCaL | 3.1.0，独立 SAT | `NLIP_CADICAL` | 无附加参数 |
| SCIP-native | SCIP 10.1.0 / PySCIPOpt 6.3.0 | `AIJ_PYTHON`、`SCIP_ROOT` | 单线程，randomseedshift=0，feastol=1e-9，相对及绝对 gap=0 |
| SCIP-MILP | 与 SCIP-native 使用同一 SCIP 10.1.0 / PySCIPOpt 6.3.0 | `AIJ_PYTHON`、`SCIP_ROOT` | 显式线性化，全部约束线性；其余线程、容差与预算同 native |
| Z3 | z3-solver 5.4.1.0 | `AIJ_PYTHON` | 优化用 Optimize，有界 SMT 用 Solver |
| CP-SAT | OR-Tools 9.15.6755 | `AIJ_PYTHON` | 单线程，seed=0，有理系数精确缩放 |
| Gurobi | 14.0.0 | `AIJ_PYTHON` | Threads=1，Seed=0，NonConvex=2，gap=0，FeasibilityTol/IntFeasTol=1e-9 |
| cvc5 | 1.4.2，仅 SMT | `AIJ_PYTHON` | 输出模型，增量模式，seed=0 |

SCIP-MILP 复用已经安装的 SCIP 和 PySCIPOpt，无需另下载一个程序。`experiment.py` 选择 `SCIP-MILP`，`worker.py` 调用既有 `milp` 路线，结果保留独立方法名称。建模时间计入总预算，返回解回代原问题。

各 Python 基线按剩余求解预算设置内部时限。外部后端参数统一保存在 `02_jobs/config.json` 的 `external_solver_args`，版本、模式、种子口径在 `solver_metadata`。站点配置工具只解析可执行文件和nuwls路径，单实例入口直接读取同一份默认参数。MaxHS输出模型的两个参数由现有调用接口补齐。

**种子与重复口径**

每个实例与方法运行一次，不增加重复种子维度。MIPO的0、1、2是每组参数中三个不同输入的编号，不是求解种子。

| 求解器 | 固定口径 |
|---|---|
| WMaxCDCL | 显式 `-rnd-seed=91648253`，与当前源代码默认值相同；该选项要求大于0 |
| SCIP-native / SCIP-MILP | `randomization/randomseedshift=0`，其余组件参数保持固定版本默认 |
| CP-SAT / Gurobi / cvc5 | 分别为 `random_seed=0`、`Seed=0`、`seed=0` |
| CaDiCaL | 固定3.1.0版本，使用默认seed=0 |
| Z3 | 固定版本默认，不额外覆盖随机参数 |
| MaxHS / UWrMaxSAT | 固定构建与组件默认，不额外覆盖随机参数 |
| EvalMaxRes及nuwls | 固定发行包与默认设置；当前前端未暴露独立种子选项，不宣称重复运行完全确定 |

统一的是固定版本、固定参数和如实记录的种子策略，并非所有软件强行使用相同数字。`repeats_per_configuration=1` 记录当前单次运行方案。MaxHS的core seeding选项不是随机种子选项。

**MatriCS入口与待确认项**

| 程序 | 路径 | 状态 |
|---|---|---|
| WMaxCDCL | `/scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static` | 学长提供的独立程序路径；两阶段与端到端入口均采用此模式 |
| CaDiCaL | `/scratch/jzhang/SATSolvers/Cadical/cadical-rel-3.1.0/build/cadical` | 学长提供的路径，现场确认权限和版本 |
| UWrMaxSAT | `/users/scherif/ComputeSpace/solvers/bin/uwrmaxsat` | 默认部署位置，实际独立程序位置待确认 |
| MaxHS | `/users/scherif/ComputeSpace/solvers/bin/maxhs` | 默认部署位置，实际安装及SCIP构建待确认 |
| EvalMaxRes / nuwls | `/users/scherif/ComputeSpace/solvers/bin/EvalMaxSAT`、同目录`nuwls` | 默认部署位置，实际安装待确认 |

正式模式使用上述独立程序。`run_EXACT-W_wmaxcdclS6` 和 UWrMaxSAT 的 `run_EXACT-W` 竞赛脚本不作为本配置的默认入口；不能将其路径代入后继续标记为同一求解模式。符合版本要求的已有独立程序直接复用，仅修改配置区路径。Ubuntu已验证配置参数和小例，MatriCS部署状态由操作者确认。

### 4. 资源与并发

| 项目 | 当前设置 | 修改位置 |
|---|---|---|
| 分区 | `bigmem-amd` | `submit_shell.sh::NLIP_PARTITION` |
| 每个正式作业 | 一个配置、一个独占节点 | `02_jobs/internal/prepare.py`，启用 `--exclusive` |
| 每作业实例并发 | **60**，每个实例绑定不同物理核 | `submit_shell.sh::NLIP_WORKERS` |
| 每作业内存 | `970G` | `submit_shell.sh::NLIP_JOB_MEMORY_GIB` |
| 单实例内存 | 进程树 RSS 上限 **16 GiB** | `submit_shell.sh` 配置区第 5 节 |
| 同时运行配置作业 | 最多 **1** 个 | `submit_shell.sh::NLIP_CONCURRENT_JOBS` |
| 单实例时限 | 求解 3,600 秒、验解 120 秒、外围上限 4,000 秒 | `submit_shell.sh` 配置区第 5 节 |
| Slurm 作业时限 | 按最大配置、60并发和外围预算生成，当前主批数组申请8小时 | `02_jobs/internal/prepare.py` |
| 数值库线程 | OMP、OpenBLAS、MKL 均为 1 | `02_jobs/submit_shell.sh` |

正式作业和真实实例 `pilot` 均申请独占节点。`pilot` 申请 60 CPU / 970G 检查物理核配置，实际仅并发运行 2 个实例；依赖与授权检查包含在同一个试跑作业内。

NLIP 与 DiverseSAT 若使用同一 MatriCS 账户，按账户总额度调度。两个项目同时运行时应协调并发，不能分别按独占全部额度估算时间。

## 二、运行步骤

### 1. 实验前确认

**按既定方案部署，只需编辑 `02_jobs/submit_shell.sh` 开头的配置区。** 软件和环境先准备好，再填写实际路径；配置生成工具不会安装软件。使用上节规定的独立程序与固定模式，不需要采用竞赛启动脚本。

**更新仓库**

已有 checkout 沿用下面的目录，在旧作业结束后更新。更新前保留自己填写的配置区，更新后核对；数据保持原位置。

```bash
cd '/scratch/scherif/NLIP/AIJ/repo'
git pull --ff-only origin main
```

只有尚未克隆时才执行：

```bash
git clone https://github.com/ZhenglingYangli/NLIP-AIJ.git \
  '/scratch/scherif/NLIP/AIJ/repo'
cd '/scratch/scherif/NLIP/AIJ/repo'
```

**环境与配置区**

MatriCS复用现有 **python/3.11.7** 模块，在 `/users/scherif/ComputeSpace/solvers/nlip-python311` 建项目虚拟环境，安装 `02_jobs/requirements.txt` 和 `03_sumup/requirements-analysis.txt` 的全部依赖。已有同版本环境直接复用。外部软件按第一部分准备，所有路径应在计算节点可访问。服务器需提供 Bash、Git、Slurm 和绑核工具 `taskset`。

SCIP 10.1.0 安装应包含头文件和共享库，PySCIPOpt 实际加载的 SCIP 也需为该版本。Gurobi 14.0.0 需计算节点可用的完整授权。若新编译求解器，另需支持 C++17 的 GCC/G++、make/CMake、patch、GMP/MPFR/zlib 开发库和 Python 开发头文件。需要站点模块时，将实际 `module load` 命令写入 `ENV_COMMANDS`。

| 配置项 | 确认和修改内容 |
|---|---|
| `NLIP_PROJECT` | 模板自动取项目根目录，无需手动填写 |
| `NLIP_BOOTSTRAP_PYTHON`、`AIJ_PYTHON` | MatriCS已确认 `python/3.11.7`；将引导命令填为其绝对路径，实验解释器填项目虚拟环境路径 |
| **`NLIP_BENCHMARK_ROOT`** | 已填 `/scratch/scherif/NLIP/benchmarks`，其下包含 `qplib_fully_passed/`、`smt_0_10/`，以及八个 JSON 家族目录（见实验范围） |
| **`NLIP_DIVERSE_ROOT`** | 已填 `/scratch/scherif/NLIP/benchmarks/diverse_sat`，使用 NLIP 的 108 个输入清单 |
| `NLIP_MIPO_ROOT` | 已填 `/scratch/scherif/NLIP/benchmarks/mipo`，确认清单中的 261 个 JSON 齐全，原始870个不删除 |
| `NLIP_SOFTWARE` | 新安装根目录 `/users/scherif/ComputeSpace/solvers`；已有程序可保留在 `/scratch/jzhang/SATSolvers/` 等实际位置 |
| `NLIP_CADICAL` | 已填学长提供的 CaDiCaL 路径，现场核对即可 |
| `NLIP_MAXHS`、`NLIP_EVALMAXRES`、`NLIP_EVALMAXRES_HELPER` | **确认并填写实际程序路径**；模板中的 `bin/` 路径只是默认安装位置 |
| `NLIP_WMAXCDCL`、`NLIP_UWRMAXSAT` | WMaxCDCL已填学长提供的独立程序；UWrMaxSAT填独立uwrmaxsat实际位置，不填竞赛启动脚本 |
| `SCIP_ROOT` | SCIP 10.1.0 实际安装根目录，脚本自动选择 `lib/` 或 `lib64/` |
| `GRB_LICENSE_FILE` | 文件授权时填写；已有站点授权则沿用 |
| 资源变量 | 核对第一部分默认值，变更后重新生成尚未提交的作业计划 |

**数据目录已按 MatriCS 的实际整理结果填写。** 现场主要确认 Python 环境、求解器实际安装路径和授权。若数据再次迁移，只改脚本配置区；不再读取独立环境文件。

MIPO 若仍为 `integer/txtfiles/` 中的原始 TXT，准备好 Python 后转换一次；已有 JSON 则跳过。

```bash
source 02_jobs/submit_shell.sh
"$AIJ_PYTHON" 02_jobs/data/convert_mipo.py \
  "$NLIP_MIPO_ROOT/integer/txtfiles" \
  "$NLIP_MIPO_ROOT" \
  00_benchmark/manifests/mipo_list.txt
```

数据可以位于项目之外，只需在脚本开头填写三个数据路径，无需移动数据。`00_benchmark/manifests/` 保存名单，不是要求数据必须放入该目录。

`source 02_jobs/submit_shell.sh` 仅加载配置，供安装环境和导出结果使用，不生成计划，也不提交作业。实际生成计划使用 `bash 02_jobs/submit_shell.sh pilot` 或 `main`。本地修改配置区无需另作 Git 提交；求解核心和内部运行代码仍需提交后才能正式运行。

**文件关系**

`submit_shell.sh 配置区 → 本站配置与提交计划 → jobslurm.sh → 内部运行器 → 求解及原问题验解 → 03_sumup 汇总`。

| 目录 | 内容 |
|---|---|
| `00_benchmark/manifests/` | 十二类输入名单，真实数据仍使用配置区中的实际路径 |
| `01_codes/` | 求解核心、编码、解析和直接建模基线 |
| `02_jobs/` | 两个 Shell 操作文件、内部运行器、配置和数据准备工具 |
| `03_sumup/` | 汇总、绘图和结果导出 |

操作时只编辑 `02_jobs/submit_shell.sh` 开头的配置区。`02_jobs/config.cluster.json` 自动生成，每批保存独立配置，不需要手动修改；`internal/` 无需手动运行。已有旧版 `jobs/config.cluster.json` 中的有效路径先填入脚本配置区；旧数据和旧结果保留原处。

<details>
<summary>缺少软件时的下载与编译命令（按需展开）</summary>

以下命令对应第一部分的独立程序安装方案。学长已提供的三个程序直接复用，跳过其下载和编译段。补装其他程序时仅执行对应段落。CaDiCaL、WMaxCDCL、UWrMaxSAT 的备用安装命令写入共享目录的 bin/，不会覆盖学长的竞赛启动脚本；实际改用备用程序时另行更新脚本配置区 和运行模式。

#### A.1 外部求解器下载

只下载缺少的固定版本。WMaxCDCL 和 EvalMaxRes 解包后即可使用，其他源码在 A.3 编译。

先查看共享目录和旧站点配置中的程序路径。

```bash
find /users/scherif/ComputeSpace/solvers -maxdepth 5 \
  \( -type f -o -type l \) \
  \( -name maxhs -o -name 'wmaxcdcl*' -o -name uwrmaxsat \
     -o -name EvalMaxSAT -o -name nuwls -o -name cadical \) -print
```

对照第 2 部分逐个确定是否复用。目录名或“能启动”不足以确认版本。CaDiCaL 可用其 `--version` 输出核对 3.1.0。其他程序结合原安装记录、发行包和源码版本确认。MaxHS 要求指定提交及 SCIP 构建，WMaxCDCL 要求 MSE2026 的独立 `wmaxcdcl_static`，UWrMaxSAT 要求 2.0.6 及本轮依赖，EvalMaxRes 与 nuwls 要来自同一 MSE2026 发行包。历史 `wmaxcdcl_24` 不能代替 2026 版。

**已有版本符合要求**，把其真实路径填入 `02_jobs/submit_shell.sh`，重新 `source 02_jobs/submit_shell.sh`，跳过该软件的下载、解包和编译。**版本不符或来源无法确认**，保留旧安装，在下述目录补装固定版本。先完成路径选择，再执行下载段。若默认目标文件已经存在但版本不符，保留它，将对应变量改为共享目录内带版本号的文件或软件目录，例如 `$NLIP_SOFTWARE/bin/cadical-3.1.0`。后面的安装命令使用这些变量作为目标，不覆盖旧程序。SCIP 同理可指定 `$NLIP_SOFTWARE/scip-10.1.0`。所有软件已符合要求时，直接进入 A.2。

**【存在缺少的软件时执行】** 下载在能访问外网的登录节点进行，编译按本站政策在允许的节点执行。

```bash
mkdir -p "$NLIP_SOFTWARE/downloads" "$NLIP_SOFTWARE/src" "$NLIP_SOFTWARE/bin"
uname -m
getconf GNU_LIBC_VERSION
```

**【仅缺少 SCIP 10.1.0 时执行】** 以下包用于 `x86_64` 且 glibc 不低于 2.28 的 Linux。其他平台请管理员提供同版本安装。来源为 [SCIP 10.1.0 官方发布](https://github.com/scipopt/scip/releases/tag/v10.1.0)。

```bash
(
set -e
cd "$NLIP_SOFTWARE/downloads"
curl --fail --location --retry 3 --connect-timeout 20 --max-time 1800 \
  -o scip-10.1.0-linux.tgz \
  'https://github.com/scipopt/scip/releases/download/v10.1.0/scipoptsuite-10.1.0-glibc2_28-amd64.tgz'
mkdir -p "$SCIP_ROOT"
tar -xzf scip-10.1.0-linux.tgz -C "$SCIP_ROOT" --strip-components=1
)
```

复用 SCIP 时，`SCIP_ROOT` 指向已有 10.1.0 安装，并同时提供头文件和共享库。无论复用还是新装，均检查下列路径。

```bash
if [[ -f "$SCIP_ROOT/lib/libscip.so" ]]; then
  export SCIP_LIBRARY_DIR="$SCIP_ROOT/lib"
else
  export SCIP_LIBRARY_DIR="$SCIP_ROOT/lib64"
fi
test -f "$SCIP_ROOT/include/scip/scip.h"
test -f "$SCIP_LIBRARY_DIR/libscip.so"
ldd "$SCIP_LIBRARY_DIR/libscip.so"
```

`ldd` 出现 `not found` 时先解决依赖。不要把整个第三方 `lib64` 加入全局 `LD_LIBRARY_PATH`，下文把所需搜索路径写入新编译程序。

以下三个源码段相互独立，仅执行需要新装的软件对应段。已完整下载的同版本归档可直接解包，跳过 `curl`。解包到该软件的新编译目录，保留已有可用安装。

**【仅缺少 UWrMaxSAT 2.0.6 时执行】** 一并准备其内部依赖。这里的内部 CaDiCaL 3.0.0 与独立 SAT 基线的 3.1.0 分开。

```bash
(
set -e
cd "$NLIP_SOFTWARE/downloads"
while read -r name filename url; do
  curl --fail --location --retry 3 --connect-timeout 20 --max-time 600 -o "$filename" "$url"
  mkdir -p "$NLIP_SOFTWARE/src/$name"
  tar -xzf "$filename" -C "$NLIP_SOFTWARE/src/$name" --strip-components=1
done <<'SOURCES'
uwrmaxsat uwr-2.0.6.tar.gz https://codeload.github.com/marekpiotrow/UWrMaxSat/tar.gz/refs/tags/v2.0.6
cominisatps cominisatps.tar.gz https://codeload.github.com/marekpiotrow/cominisatps/tar.gz/f5a634f34eaefee40c043c2ca8062471b07650fa
cadical cadical.tar.gz https://codeload.github.com/arminbiere/cadical/tar.gz/refs/tags/rel-3.0.0
maxpre maxpre.tar.gz https://codeload.github.com/Laakeri/maxpre/tar.gz/721f5dd129a7d50bda2d1b0d6729877ac1d3d768
SOURCES
)
```

**【仅缺少指定提交的 MaxHS 时执行】**

```bash
(
set -e
cd "$NLIP_SOFTWARE/downloads"
curl --fail --location --retry 3 --connect-timeout 20 --max-time 600 \
  -o MaxHS-b1e21b6.tar.gz \
  'https://codeload.github.com/ASchidler/MaxHS/tar.gz/b1e21b67cfe8ac2fd6b2dfb4b2b6b74eb3585740'
mkdir -p "$NLIP_SOFTWARE/src/maxhs"
tar -xzf MaxHS-b1e21b6.tar.gz -C "$NLIP_SOFTWARE/src/maxhs" --strip-components=1
)
```

**【仅缺少独立 CaDiCaL 3.1.0 时执行】**

```bash
(
set -e
cd "$NLIP_SOFTWARE/downloads"
curl --fail --location --retry 3 --connect-timeout 20 --max-time 600 \
  -o cadical-3.1.0.tar.gz \
  'https://codeload.github.com/arminbiere/cadical/tar.gz/refs/tags/rel-3.1.0'
mkdir -p "$NLIP_SOFTWARE/src/cadical-3.1.0"
tar -xzf cadical-3.1.0.tar.gz -C "$NLIP_SOFTWARE/src/cadical-3.1.0" --strip-components=1
)
```

以下两个发行包来自 [MSE2026 官方发行记录](https://zenodo.org/records/21358014)，分别按需安装。

**【仅缺少 WMaxCDCL2026 时执行】** 安装独立静态版。

```bash
(
set -e
cd "$NLIP_SOFTWARE/downloads"
curl --fail --location --retry 3 --connect-timeout 20 --max-time 1800 \
  -o solver-WMaxCDCL2026.zip \
  'https://zenodo.org/api/records/21358014/files/solver-WMaxCDCL2026.zip/content'
"$NLIP_BOOTSTRAP_PYTHON" - <<'PY'
import os, zipfile
from pathlib import Path
root = Path(os.environ['NLIP_SOFTWARE'])
with zipfile.ZipFile(root / 'downloads/solver-WMaxCDCL2026.zip') as z:
    target = root / 'bin/wmaxcdcl_static'
    target.write_bytes(z.read('WMaxCDCL2026/bin/wmaxcdcl_static'))
    target.chmod(0o755)
    print('已安装', target)
PY
)
```

**【仅缺少 EvalMaxRes 或其配套 nuwls 时执行】** 新装时两者使用模板中的新路径，已有完整配套安装则整段跳过。

```bash
(
set -e
cd "$NLIP_SOFTWARE/downloads"
curl --fail --location --retry 3 --connect-timeout 20 --max-time 1800 \
  -o solver-EvalMaxRes.zip \
  'https://zenodo.org/api/records/21358014/files/solver-EvalMaxRes.zip/content'
"$NLIP_BOOTSTRAP_PYTHON" - <<'PY'
import os, zipfile
from pathlib import Path
root = Path(os.environ['NLIP_SOFTWARE'])
with zipfile.ZipFile(root / 'downloads/solver-EvalMaxRes.zip') as z:
    for name, key in [('EvalMaxSAT', 'NLIP_EVALMAXRES'), ('nuwls', 'NLIP_EVALMAXRES_HELPER')]:
        target = Path(os.environ[key])
        target.write_bytes(z.read('EvalMaxRes/bin/' + name))
        target.chmod(0o755)
        print('已安装', target)
PY
)
```

若 MatriCS 下载失败，可在能联网的机器下载同一链接并上传到 `$NLIP_SOFTWARE/downloads/`，跳过 `curl` 后执行对应解包命令。无需更改固定版本。

#### A.2 Python 环境与 MIPO 转换

固定 Python 依赖安装及 SCIP 链接方式如下，已有同版本环境直接复用。

**【直接运行】** 仅在环境不存在时创建，已安装的同版本 Python 包由 pip 直接复用。MatriCS使用已确认的Python3.11.7，先加载该模块。

```bash
cd "$NLIP_PROJECT"
if [[ ! -x "$AIJ_PYTHON" ]]; then
  "$NLIP_BOOTSTRAP_PYTHON" -m venv "${AIJ_PYTHON%/bin/python}"
fi
"$AIJ_PYTHON" -m pip install -r 02_jobs/requirements.txt -r 03_sumup/requirements-analysis.txt
"$AIJ_PYTHON" -m pip install 'cmake==4.4.4'
cmake --version
```

CMake 是安装工具，不参与论文性能测量。随后核对 Python 中实际加载的 SCIP。如果已经是 10.1.0，不重新编译 PySCIPOpt。

```bash
"$AIJ_PYTHON" - <<'PY'
from pyscipopt import Model
m = Model()
print('Python 实际 SCIP', m.getMajorVersion(), m.getMinorVersion(), m.getTechVersion())
PY
```

**【条件执行，只有实际 SCIP 不是 10.1.0 才执行】** 为 `lib`/`lib64` 差异建立本机连接目录，然后按 [PySCIPOpt 官方构建说明](https://pyscipopt.readthedocs.io/en/latest/build.html) 从源码连接该 SCIP。

```bash
(
set -e
mkdir -p "$NLIP_SOFTWARE/scip-python"
ln -sfn "$SCIP_ROOT/include" "$NLIP_SOFTWARE/scip-python/include"
ln -sfn "$SCIP_LIBRARY_DIR" "$NLIP_SOFTWARE/scip-python/lib"
export SCIPOPTDIR="$NLIP_SOFTWARE/scip-python"
"$AIJ_PYTHON" -m pip install --force-reinstall --no-deps --no-cache-dir \
  --no-binary=pyscipopt 'pyscipopt==6.3.0'
)
```

**【直接运行】** 必须显示 `SCIP: 10.1.0` 和 `Python 依赖检查通过` 后继续。错误中缺少头文件时补齐本节所列的开发环境，不以降低版本绕过。

```bash
cd "$NLIP_PROJECT"
"$AIJ_PYTHON" 02_jobs/tools/check_environment.py
```

**只有 MIPO 尚未转换为 JSON 时执行。** 原始 TXT 的位置来自此前 MatriCS 目录记录。转换器确认原始870个TXT中包含清单所选261个，再只写出选中实例，并保留精确十进制系数。

```bash
"$AIJ_PYTHON" 02_jobs/data/convert_mipo.py \
  "$NLIP_MIPO_ROOT/integer/txtfiles" \
  "$NLIP_MIPO_ROOT" \
  00_benchmark/manifests/mipo_list.txt
```

#### A.3 从源码生成可执行程序（仅缺少现成程序时需要）

源码是开发者编写的程序文件，编译是用编译器将它生成可运行的程序。已有求解器或发行包已提供可执行程序时，跳过对应编译段。学长提供的 CaDiCaL、WMaxCDCL、UWrMaxSAT 均优先复用；本节仅供缺少现成程序时补装参考。

以下编译示例使用两个进程，可能需要数分钟到数十分钟。最后的链接阶段可能一段时间没有新输出。**【需要管理员确认】** 如果登录节点不允许编译，先申请交互计算资源并执行 `source "$NLIP_PROJECT/02_jobs/submit_shell.sh"` 恢复模块和路径，再执行。新节点必须能访问同一软件目录。

**【仅新装独立 CaDiCaL 3.1.0 时执行】** 已复用同版本程序则跳过。

```bash
(
set -e
cd "$NLIP_SOFTWARE/src/cadical-3.1.0"
./configure
make -j2
cp build/cadical "$NLIP_SOFTWARE/bin/cadical"
"$NLIP_SOFTWARE/bin/cadical" --version
)
```

**【只有新编译 UWrMaxSAT 或 MaxHS 时执行】** 本段读取 SCIP 实际使用的 MPFR/GMP 库。两者都复用时跳过。

```bash
export MPFR_LIBRARY_FILE="$(ldd "$SCIP_LIBRARY_DIR/libscip.so" | awk '$1 ~ /^libmpfr\.so/ {print $3; exit}')"
export GMP_LIBRARY_FILE="$(ldd "$SCIP_LIBRARY_DIR/libscip.so" | awk '$1 ~ /^libgmp\.so/ {print $3; exit}')"
export CXX_RUNTIME_DIR="$(dirname "$(readlink -f "$(g++ -print-file-name=libstdc++.so.6)")")"
test -f "$MPFR_LIBRARY_FILE"
test -f "$GMP_LIBRARY_FILE"
mkdir -p "$NLIP_SOFTWARE/link-libs"
ln -sfn "$MPFR_LIBRARY_FILE" "$NLIP_SOFTWARE/link-libs/libmpfr.so"
ln -sfn "$GMP_LIBRARY_FILE" "$NLIP_SOFTWARE/link-libs/libgmp.so"
printf 'SCIP 库目录 %s\nMPFR %s\nGMP %s\n' "$SCIP_LIBRARY_DIR" "$MPFR_LIBRARY_FILE" "$GMP_LIBRARY_FILE"
```

若配套库无法解析，先让管理员解决 SCIP 的动态依赖。这里的软链接只建在 `$NLIP_SOFTWARE/link-libs/`，不修改系统库。

**【仅新装 UWrMaxSAT 时执行】** 已复用符合要求的程序则跳过。 此内部 CaDiCaL 固定为 3.0.0，与刚才独立安装的 3.1.0 分开。

```bash
(
set -e
cd "$NLIP_SOFTWARE/src/cominisatps"
for name in core simp mtl utils; do
  if [[ ! -d "$name" ]]; then ln -sfn "minisat/$name" "$name"; fi
done
cd "$NLIP_SOFTWARE/src/cadical"
patch -p1 < ../uwrmaxsat/cadical.patch
./configure --no-contracts --no-tracing
make -j2
cd "$NLIP_SOFTWARE/src/maxpre"
sed -i 's/-g/-D NDEBUG/' src/Makefile
make lib -j2
cd "$NLIP_SOFTWARE/src/uwrmaxsat"
cp config.cadical config.mk
"$AIJ_PYTHON" - <<'PY'
import os
from pathlib import Path
p = Path('config.mk')
t = p.read_text()
t = t.replace('-lmpfr', os.environ['MPFR_LIBRARY_FILE'])
t = t.replace('MCL_INCLUDE+=-I../scipoptsuite-10.0.3/scip/src -I../scipoptsuite-10.0.3/build/scip',
              'MCL_INCLUDE+=-I' + os.environ['SCIP_ROOT'] + '/include')
t = t.replace('MCL_LIB+=-L../scipoptsuite-10.0.3/build/lib -lscip -lsoplex-pic',
              'MCL_LIB+=-L' + os.environ['SCIP_LIBRARY_DIR'] + ' -lscip')
rpath = os.environ['CXX_RUNTIME_DIR'] + ':' + os.environ['SCIP_LIBRARY_DIR']
t += '\nMCL_LIB+=-Wl,-rpath,' + rpath + '\n'
p.write_text(t)
PY
make r -j2 LDFLAG_STATIC=
cp build/release/bin/uwrmaxsat "$NLIP_SOFTWARE/bin/uwrmaxsat"
)
```

如果从失败处重新编译，已经成功应用的 `patch` 不重复运行。修改源码或补丁状态不清楚时，重新解压该源码到空的新临时编译目录再做，不删正式结果。

**【仅新装 MaxHS 时执行】** 启用 SCIP 后端，已复用指定提交及构建的程序则跳过。

```bash
(
set -e
cd "$NLIP_SOFTWARE/src/maxhs"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DUSE_SCIP=ON \
  -DSCIP_INCLUDE="$SCIP_ROOT/include" -DSCIP_LIB="$SCIP_LIBRARY_DIR" \
  -DMPFR_LIB="$NLIP_SOFTWARE/link-libs" -DGMP_LIB="$NLIP_SOFTWARE/link-libs" \
  -DCMAKE_INSTALL_RPATH="$CXX_RUNTIME_DIR;$SCIP_LIBRARY_DIR"
cmake --build build --parallel 2
cp build/maxhs "$NLIP_MAXHS"
)
```

**【直接运行，安装结果检查】** 应列出六个可执行文件。`ldd` 若提示某个文件为静态程序，这是正常情况；动态程序出现 `not found` 时不能继续正式实验。

```bash
ls -l "$NLIP_MAXHS" "$NLIP_WMAXCDCL" "$NLIP_UWRMAXSAT" \
  "$NLIP_EVALMAXRES" "$NLIP_EVALMAXRES_HELPER" "$NLIP_CADICAL"
ldd "$NLIP_MAXHS"
ldd "$NLIP_UWRMAXSAT"
ldd "$NLIP_EVALMAXRES"
"$NLIP_CADICAL" --version
cd "$NLIP_PROJECT"
```

</details>

### 2. 一次试跑

环境和求解器准备好后，执行下面两条命令。第一条检查数据和程序路径、生成计划，第二条提交计算节点并等待结果。

```bash
bash 02_jobs/submit_shell.sh pilot
bash 02_jobs/submit_all.sh
```

试跑自动完成 Python 依赖与完整 Gurobi 授权检查，并用四个真实输入覆盖63 个代表性配置，覆盖现有求解路线，执行原问题验解和最优值一致性检查。无需另行提交依赖检查、小例测试、授权检查等多个作业。

默认每实例求解 60 秒、验解 10 秒、外围 80 秒，内存 16 GiB，实际并发 2；申请完整的 60 CPU / 970G 独占节点用于核对正式资源。试跑参数在脚本配置区的第 6 节。结果为 `TEST PASSED` 才进入正式运行；`TEST FAILED` 会给出原因和日志位置。超时也会判失败，需要查看原因，不能当作已完成验收。

试跑结果保存在 `02_jobs/results/pilot/批次时间/`，不会混入论文正式结果。试跑前确认独立程序的位置、版本和商业求解器授权。

### 3. 正式实验

主批使用同样的两步操作，提交后无需保持终端在线。第一条显示 **197 个配置、14,337 次运行**，第二条提交配置数组并保存作业编号，数组结束后自动汇总。

```bash
bash 02_jobs/submit_shell.sh main
bash 02_jobs/submit_all.sh
```

共享消融单独提交，预期 **2 个配置、411 次运行**。协调账户配额后执行。

```bash
bash 02_jobs/submit_shell.sh decomposition
bash 02_jobs/submit_all.sh
```

结果分别保存在 `02_jobs/results/main/批次时间/` 和 `02_jobs/results/decomposition/批次时间/`。每批都有自己的提交计划、编号和原始日志。`submit_all.sh` 指向最近一次生成的计划，生成下一批前先提交当前批。已经提交的计划不能直接重复提交。

### 4. 实验后收集

自动汇总产生批次内的 `results.csv` 和 `summary.json`。下面将已完成批次的结果与 Slurm 记录整理为四个交接文件，`ACTUAL_BATCH` 替换为准备阶段显示的真实目录名。

```bash
source 02_jobs/submit_shell.sh
"$AIJ_PYTHON" 03_sumup/export_results.py \
  --campaign '02_jobs/results/main/ACTUAL_BATCH' --summarize
```

程序等待该批作业结束，检查结果是否齐全、成功结果是否通过原问题验解，再导出 `all_results.csv`、`status-counts.json`、`run-info.json` 和 `slurm-accounting.psv`。消融批次同样单独导出。需要将这四个文件提交 GitHub 时，在命令末尾加 `--push`。

生成的计划、缓存、环境、本地测试和原始运行日志均不进入源码提交。`TIMEOUT`、`OOM` 等真实失败保留在结果中，作业结束不等于所有实例成功。
