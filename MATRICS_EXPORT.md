# MatriCS 独立转换与交接

代码从 GitHub 更新，数据单独上传。当前正式清单为879个输入。第1–6步准备编码环境、检查完整公式并导出WCNF/CNF，不需要安装外部MaxSAT求解器或商业基线。第7步将已导出的公式交给外层测试脚本，通过单实例入口调用已安装的求解器。

## NLIP 优化和两阶段交接

单题入口在 `01_codes` 下运行 `python -m nlipsat instance.json --preset optimized --verify`。先设置 `NLIP_WMAXCDCL`。优化预设启用精确共享 BIN+D、变量域投影、区间编码、超额成本与后端超限硬化。通用预设 `mainline` 保留 RC2。

在 `NLIP-instance-export` 中，`bash submit_shell.sh smoke optimized` 只生成 11 个家族的示例计划。多个家族复用同一小例。`optimized` 独立覆盖全部 729 个优化输入，不沿用旧 BIN+D 子集。默认 `all` 是旧配置，包含 SMT。两个矩阵分别生成、计时与汇总。

第二阶段按 `encoding_results.csv` 选取 `ENCODED` 的 WCNF，在作业中先执行 `module load python/3.11.7`，再从 `NLIP-instance-export` 运行 `bash run_wmaxcdcl.sh "$formula"`，其中 `formula` 是导出文件绝对路径。同目录保留 `job.json`、`result.json` 和 `recovery.pkl`，仅使用本项目可信批次。保留失败项及日志，避免只汇总成功任务。

- `unsupported_backends` 记录已知不适用的后端。`hardening_candidates` 标出需尝试精确硬化的后端，仍须运行第二阶段。临时公式仅供求解，代价和原题验解使用原公式。
- 脚本默认写入 `/scratch/$USER/nlip-wmaxcdcl/批次/家族/配置/实例/`，可设置 `NLIP_OUTPUT_ROOT` 改用新的输出根目录。该目录的 `result.json` 保存任务、版本、后端参数、状态、精确目标值、验解和时间。`total_wall_seconds = encode_wall_seconds + solve_wall_seconds`。求解时间包含入口初始化 `setup_seconds`、读入、必要的硬化和后端执行，不能重复相加。求解子进程预算扣除转换和初始化。验解时间 `verify_wall_seconds` 单列，限时 120 秒。
- 原题验解证明返回赋值满足约束且目标值正确。最优性状态由后端报告。求解时只能使用与转换批次匹配的代码与选项。不同后端复用公式时分别计入完整编码时间。

## 原批次记录

旧正式作业 723982 包含 3,299 项。仅看 NLIP 优化有 2,549 项，其中 2,327 项完成，105 项内存超限，117 项转换出错。下列旧站点设置仅供复现，使用新预设时须另建批次。

转换阶段不需要外部 MaxSAT 程序。下列求解器部署信息为历史记录。

- MaxHS配置入口 `/users/scherif/ComputeSpace/solvers/bin/maxhs` 尚不存在。已有 `/users/scherif/ComputeSpace/solvers/maxhs` 提供CPLEX选项，与约定的SCIP构建及 `-optimizer=scip -optimizer-threads=1 -no-lp-harden-reduced` 参数不匹配，不能仅改路径替代。需准备约定构建，或另行决定修改MaxHS实验模式。
- UWrMaxSAT按用户决定复用现有2.0.0，配置参数的帮助调用已通过。其内嵌SCIP版本尚未独立确认；未完成计算节点端到端小例。
- WMaxCDCL、CaDiCaL与EvalMaxRes/nuwls已定位，启动检查不等于计算节点求解与原问题验解通过。
- 本次项目环境仅安装编码依赖。SCIP/PySCIPOpt、CP-SAT、Gurobi、cvc5的基线环境和计算节点可用授权尚待准备或核对。

BIN与BIN+D的辅助定义方式保持现状，相关控制变量问题按用户决定暂不修改；实验不能把全部差异归因于分解本身。BIN+D实例范围已确定为353个，乘法节点缓存消融覆盖MIPO159与SMT150。

## 1. 本地上传新增数据

在 Windows PowerShell 执行。`matrics_sami` 是已有 SSH 别名。

```powershell
scp 'D:\Users\yang\Documents\ChatGPT\NLIP-AIJ\AIJ写作\04-AIJ实验运行\NLIP-private-handoff\NLIP-benchmark-additions.tar.gz' matrics_sami:/scratch/scherif/NLIP/AIJ/
```

包内只有223个JSON，按 `minlplib`、`ckp_dks`、`ckp_classical`、`keeloq`、`aes`、`hadamard`、`vision`、`packing3d` 八个目录组织。原有QPLIB137、DiverseSAT108、SMT150及清单选中的MIPO261继续复用共享目录。MIPO的其他原始文件保留。

## 2. MatriCS 更新代码并放置数据

在已登录的MatriCS终端执行。先确认没有正在使用NLIP仓库的作业；其他项目的作业不受这次更新影响。若Git报告本地修改冲突，停止并保留修改，不使用reset覆盖。

```bash
bash <<'BASH'
set -euo pipefail
REPO='/scratch/scherif/NLIP/AIJ/repo'
git -C "$REPO" status --short
git -C "$REPO" pull --ff-only origin main
git -C "$REPO" log -1 --oneline
mkdir -p /scratch/scherif/NLIP/benchmarks
tar --skip-old-files -xzf /scratch/scherif/NLIP/AIJ/NLIP-benchmark-additions.tar.gz \
    -C /scratch/scherif/NLIP/benchmarks
BASH
```

目录关系如下。SAT26不再写入新结果，已有 `SAT26/benchmarks` 链接继续指向共享数据。

```text
/scratch/scherif/NLIP/
  SAT26/                         历史代码和实验
  benchmarks/                    十二类共享输入
  AIJ/
    repo/                        GitHub checkout
      00_benchmark/manifests/   879个输入的固定清单
      01_codes/                编码和求解核心
      02_jobs/                 端到端实验入口
      03_sumup/                汇总工具
      NLIP-instance-export/    本次使用的独立转换入口
        results/               转换批次，Git忽略
    archive/                     原有历史文件
```

独立工具现在随仓库更新，不需要再复制到另一份 `AIJ/NLIP-instance-export`。若以前已经有这个旧目录及结果，保留原样，本次进入 `repo/NLIP-instance-export`。

## 3. 复用 Python 3.11.7，安装编码依赖

服务器已有Python模块，项目虚拟环境只用于隔离依赖，不下载另一个Python。环境路径已填好。

```bash
module load python/3.11.7
bash <<'BASH'
set -euo pipefail
REPO='/scratch/scherif/NLIP/AIJ/repo'
NLIP_VENV='/users/scherif/ComputeSpace/solvers/nlip-python311'
if [ ! -x "$NLIP_VENV/bin/python" ]; then
    /softs/new-install/python/3.11.7/bin/python3 -m venv "$NLIP_VENV"
fi
"$NLIP_VENV/bin/python" -m pip install -r "$REPO/02_jobs/requirements-core.txt"
"$NLIP_VENV/bin/python" - <<'PY'
import sys, importlib.metadata as m
from pysat.solvers import Solver
import pindakaas, z3, psutil
assert sys.version_info[:2] == (3, 11)
expected={'python-sat':'1.9.dev24','pindakaas':'0.6.1','z3-solver':'5.4.1.0','psutil':'7.2.2'}
assert all(m.version(p)==v for p,v in expected.items())
with Solver(name='g4',bootstrap_with=[[1]]) as s:
    assert s.solve()
print(sys.executable)
print(expected)
print('ENCODING ENVIRONMENT READY')
PY
BASH
```

如环境和数据位置不同，只修改 `NLIP-instance-export/submit_shell.sh` 开头的 `REPO`、`PYTHON`、`BENCHMARK_ROOT`。`PYTHON` 明确指定项目环境，避免账户历史 `AIJ_PYTHON` 指向3.9.20。模块可填写 `ENV_COMMANDS`。默认路径与上面一致。

## 4. 确认输入齐全，运行小例

先用清单定位输入，不解析或重新验证879个模型。应输出各家族数量及 `INPUTS READY: 879`。

```bash
/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python - <<'PY'
from pathlib import Path
import json,sys
repo=Path('/scratch/scherif/NLIP/AIJ/repo')
sys.path.insert(0,str(repo/'02_jobs'))
from internal.experiment import load_config,make_jobs
c=load_config(repo/'02_jobs/config.json')
jobs=make_jobs(c,'formal','main',list(c['families']))
counts={f:len({j['input'] for j in jobs if j['family']==f}) for f in c['families']}
print(json.dumps(counts,indent=2))
assert sum(counts.values())==879
print('INPUTS READY: 879')
PY
```

随后提交小例。每次都是先生成计划，再提交最新计划。

```bash
module load python/3.11.7
cd /scratch/scherif/NLIP/AIJ/repo/NLIP-instance-export
bash submit_shell.sh smoke
bash submit_all.sh
squeue -u "$USER"
```

预期44份小例公式。记住准备命令输出的 `batch` 路径；作业结束后执行 `cat '实际batch路径/summary.json'`，应为44项 `ENCODED`。这是站点环境检查，不代表完整大实例均能完成。

## 5. AES 完整编码检查

小例作业723925已在MatriCS完成，44/44份编码成功。AES作业723938已完成，结果如下；以下命令供以后查阅，不需要重复提交。

```bash
cd /scratch/scherif/NLIP/AIJ/repo/NLIP-instance-export
bash submit_shell.sh aes-check
bash submit_all.sh
squeue -u "$USER"
```

预期24份公式。作业申请一个 `bigmem-amd` 独占节点、18核、290G、4小时。每份编码最多3600秒和16GiB RSS，编码后逐份以120秒和16GiB检查作者赋值、目标恢复和原问题回代。编码前不固定原变量。

作业结束后，将实际批次路径填入并查看。

```bash
BATCH='/填入准备命令输出的aes-check批次路径'
cat "$BATCH/summary.json"
cat "$BATCH/aes-check.json"
tail -n 25 "$BATCH"/slurm-*.log
```

实际结果为20项 `ENCODED`，且20项参考赋值、目标恢复和原问题回代均为 `CHECKED`。`aes_8bit_template_tasca_256support` 的OH、UNA、BIN、BIN+D四项在16 GiB单实例上限下为 `OOM`。`aes-check.json` 的 `passed=false` 和Slurm退出码1如实表示未达到24/24，不是其余20项正确性失败。本次保持879输入及16 GiB统一预算，正式转换保留该实例和失败状态；不得将4项OOM当成求解器超时或从结果中删去。

## 6. 原批次的转换与交接

以下命令会准备包括 SMT 的旧矩阵。正式运行前核对所选矩阵、批次目录、资源和版本。

```bash
cd /scratch/scherif/NLIP/AIJ/repo/NLIP-instance-export
bash submit_shell.sh formal all
bash submit_all.sh
```

预期3299份公式计划，包括2990份主编码和309份共享消融。默认一个 `bigmem-amd` 独占节点、60个实例并发、970G、57小时作业上限；每实例3600秒和16GiB RSS。作业时限是预算上限，不是运行时间预测。不要同时提交第二个正式NLIP批次。

转换结果保存在准备命令显示的批次目录。完整交接该目录，保留 `plan.json`、`encoding_results.csv`、`summary.json`、各任务的 `result.json`、公式和 `recovery.pkl`。WCNF对应优化任务，CNF对应判定任务；失败任务保留状态和日志。

下一阶段的求解预算必须为 `max(0, 3600 - encode_wall_seconds)`，总时间为转换时间加求解墙钟时间。验解另计120秒。相同公式交给不同求解器时，每条结果都计完整的转换时间。

已提供下节的单实例求解入口，直接使用既有公式和转换时间。完整端到端实验入口及求解器部署见 [NLIP_GUIDE.md](NLIP_GUIDE.md)。


## 7. 交给外层测试脚本的单实例入口

作业加载 Python 后，每题调用一次脚本。`$1` 是已导出WCNF的路径。同目录下的 `result.json`、`job.json`、`recovery.pkl` 必须一并保留，不能只复制WCNF。

```bash
module load python/3.11.7
bash /scratch/scherif/NLIP/AIJ/repo/NLIP-instance-export/run_wmaxcdcl.sh "$1"
```

入口默认使用以下路径。可设置 `NLIP_PYTHON` 指定解释器，求解器可通过 `NLIP_WMAXCDCL` 指定。

```text
Python   /scratch/scherif/solvers/nlip-python311/bin/python
WMaxCDCL /scratch/jzhang/SATSolvers/WMaxCDCL_MSE26/bin/wmaxcdcl_static
参数      -verb=0 -rnd-seed=91648253
```

这里使用独立 `wmaxcdcl_static`，不是 `run_EXACT-W_wmaxcdclS6` 竞赛启动脚本。独立求解入口不自动执行 `02_jobs/submit_shell.sh`，但与它共用 `02_jobs/config.json` 中的后端参数、版本和种子口径。

程序自动读取转换时间，扣除后再启动求解器；转换失败或预算耗尽时不启动求解。求解成功后检查导出公式与原问题，随后打印兼容格式。例如转换120秒、求解800秒、验解0.2秒时输出如下。

```text
s OPTIMUM FOUND
c Status : OPTIMAL
c Encoding time : 120.000000s
c Solving time : 800.000000s
c Verification time : 0.200000s
c Total time : 920s
```

`c Total time` 已包含转换时间，外层汇总不要再加一次。该行取整数部分以兼容现有解析；论文统计使用结果JSON中的精确 `total_wall_seconds`。最大化等目标的原始数值在 `objective_exact` 中，不能把WCNF的 `o` 代价直接当成原目标。

脚本按批次、家族、配置和实例分目录输出，保证不同的 `formula.wcnf` 互不覆盖。重复运行时指定新的 `NLIP_OUTPUT_ROOT`。直接调用 Python 且省略 `--output` 时使用公式旁的 `solve-WMAXCDCL/`。采样峰值 `peak_tree_rss_bytes` 在没有有效内存样本时为 null。

其他后端使用同一个Python入口。下面是CaDiCaL示例；四个MaxSAT后端分别使用 `MAXHS`、`WMAXCDCL`、`UWRMAXSAT`、`EVALMAXRES` 标签。`--executable` 只替换程序位置，参数从统一配置读取，最后自动追加公式路径。EvalMaxRes的nuwls默认取同一目录，异地安装时通过 `NLIP_EVALMAXRES_HELPER` 指定。

```bash
/users/scherif/ComputeSpace/solvers/nlip-python311/bin/python \
  /scratch/scherif/NLIP/AIJ/repo/NLIP-instance-export/solve_instance.py \
  /实际批次/任务目录/formula.cnf \
  --solver CADICAL \
  --executable /scratch/jzhang/SATSolvers/Cadical/cadical-rel-3.1.0/build/cadical
```

外层测试程序继续负责并发、绑核和最终强制终止。建议外层硬上限为4000秒，内部仍限制转换加求解3600秒，原问题验解另给120秒。外层应以 `c Status` 或结果JSON判断TIMEOUT/OOM/INVALID等状态，不能只看进程退出。建议先发 TERM 让监督器收尾。若强杀，应覆盖单题的整个 Slurm step 或 cgroup，并由外层记录超时，进程可能来不及打印末行。

收到SIGTERM或SIGINT时，入口停止求解器进程树并保存 `INTERRUPTED`；如果外层直接SIGKILL整个入口，最后的打印和结果文件无法保证写出，强杀记录必须由外层保留。不要把缺少 `c Total time` 当作运行时间为零。每个已转换实例的独立预算不包括排队与两阶段之间的等待。
