# 柔性车间智能排产优化系统

这是一个可运行、可复现的柔性作业车间排产项目，覆盖订单—工艺—设备建模、派工基线、空闲段插入解码、模拟退火、CP-SAT 小规模精确校验、公开 Brandimarte MK01-MK10 基准、稳健性实验、消融实验、规模实验和目标权重敏感性。

主场景使用自建脱敏仿真数据。Brandimarte MK01-MK10 数据放在 `src/fjsp_opt/benchmark_data/brandimarte/`，来源、公开最优值和上下界记录在 `PUBLIC_DATA_SOURCES.md`。

> **v2.0.0 更新：** 使用正常优化预算重跑主场景，新增 Greedy-APS 全局可执行工序解码、班次/物料约束、设备故障/急单动态重排、稳定性指标和 PMC 订单文件集成。公开 Brandimarte 基准仍由独立脚本运行，不与自建主场景混写。详见 [`V2_UPGRADE.md`](V2_UPGRADE.md)。

> **v2.1.0 更新：** 新增操作级 Greedy 权重搜索、固定顺序右移重排对照、PMC 齐套周/数量缩放集成、物料延迟压力情景和小规模 CP-SAT gap；PMC 订单可通过同步脚本进入 `data/`。详见 [`V2_1_UPGRADE.md`](V2_1_UPGRADE.md)。

> **v2.2.0 更新：** 物料释放时间接入 Greedy 调参，新增 PMC v2.2 齐套契约校验/合并、故障后急单插入、计划稳定性、多种子汇总、规模运行时间、Docker 和 v2.2 CI；同步脚本支持齐套表。详见 [`V2_2_UPGRADE.md`](V2_2_UPGRADE.md)。

## 快速运行

```bash
cd flexible_job_shop_optimization
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_project.py
```

也可以安装为命令行工具：

```bash
pip install -e .
fjsp-opt
```

Windows PowerShell：

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run_project.py
```

运行测试：

```bash
python -m pytest -q
```

## 配置

默认配置在 `project_config.json`。配置包含场景规模、计划窗口、交期起点、优化预算、实验预算、空闲段插入开关、硬计划窗口校验和目标权重。

```bash
python run_project.py --config project_config.json
python run_project.py --iterations 1800 --restarts 3 --robustness-iterations 1800 --robustness-restarts 3
python run_project.py --enforce-horizon
python -m fjsp_opt --output outputs_custom
python run_public_fjsp_benchmark.py --iterations 300 --seeds 3
python run_project.py --no-public-benchmark
```

默认实验使用相同的迭代和重启预算评估主结果与稳健性种子。公开基准单独使用更高预算，以减少随机启发式在公开实例上的搜索偏差。

## 模型与解码

每个工件包含固定工艺路线，每道工序可以在一个或多个机器上加工。状态由工件优先级排列和机器选择构成。模拟退火使用交换、插入和机器切换构造邻域，局部搜索继续检查这些邻域。

排程器支持保守的空闲段插入。新工序只有在不移动已经排定工序，并且不改变后续工序已有换型要求时才插入机器空闲段。无法安全插入时会退回到机器队列末端。

验证器检查工序前置、机器不重叠、机器资格、释放时间、机器可用起点、维护窗口和时间区间一致性。加班默认是软约束，`--enforce-horizon` 可以将设备可用终点作为硬约束校验。

## 目标函数

```text
10.00 × total_tardiness
+ 0.50 × makespan
+ 0.15 × total_flow_time
+ 0.10 × total_setup_time
+ 8.00 × overtime
+ 12.00 × capacity_overload
```

权重来自 `project_config.json`，并写入 `outputs/run_metadata.json`。项目同时运行目标权重敏感性实验，展示不同业务偏好对排程的影响。

## 实验设计

### 基线比较

比较 FCFS、SPT、EDD 和 Hybrid-SA，输出 `metrics_comparison.csv`。

### 多随机种子稳健性

固定场景数据，只改变优化器随机种子。输出每个种子的运行时间、均值、中位数、标准差、95% 置信区间和优于 EDD 的比例。

### CP-SAT 精确微型基准

4 个工件、3 道工序的零换型实例使用 OR-Tools CP-SAT 求解全局最优。该实例用于验证启发式最优性差距，主场景仍使用启发式优化。

### 公开 Brandimarte MK01-MK10 基准

项目加载公开 Brandimarte MK01-MK10 实例，使用固定随机种子运行 Hybrid-SA，并将已公布的最优值或上界写入 `public_benchmark.csv`。MK01 仍保留 CP-SAT 参考解用于精确微型校验。

### 消融实验

比较 EDD、串行解码、空闲段插入、局部搜索和模拟退火组合，输出 `ablation_results.csv`。

### 规模实验

在 8、12、16、20 个工件下记录运行时间、目标改善、延期和有效率，输出 `scale_benchmark.csv`。

### 目标权重敏感性

比较默认、交期优先、流程优先和容量优先四套权重，输出 `weight_sensitivity.csv`。

## 输出文件

```text
outputs/
├── scenario.json
├── metrics_comparison.csv
├── optimized_schedule.csv
├── edd_schedule.csv
├── machine_loads.csv
├── optimizer_trace.csv
├── sensitivity_analysis.csv
├── robustness_results.csv
├── robustness_summary.csv
├── exact_micro_benchmark.csv
├── public_benchmark.csv
├── ablation_results.csv
├── scale_benchmark.csv
├── weight_sensitivity.csv
├── run_metadata.json
├── report.md
└── figures/
```

## 工程质量

- `pytest` 测试覆盖场景、派工、优化、非法机器、CP-SAT、空闲段解码和公开数据加载
- `.github/workflows/ci.yml` 提供持续集成测试
- `requirements-lock.txt` 提供可复现实验环境的版本记录
- `pyproject.toml` 提供可安装包和 `fjsp-opt` 命令行入口
- `UPGRADE_NOTES.md` 记录第三版的改动和实验边界

## 数据与限制

自建主场景仍然缺少操作员、班次、物料齐套、运输、有限缓冲区、批处理、返工和随机故障。序列相关换型矩阵目前按产品族定义，尚未细化到机器和工艺对。空闲段插入采用保守策略，完整的事件级重排和资源同步仍需要更强的排程模型。

真实部署需要接入 MES、BOM/工艺路线、标准工时、设备日历、设备状态、换型矩阵和生产管理规则。仿真结果和公开基准结果不能直接表述为真实工厂降本或交付改善。

Scenario construction now validates horizon, job and machine IDs, operation sequences, eligible machines, processing times, release and due dates, maintenance windows and setup costs before scheduling begins. BENCHMARK_PROTOCOL.md records how the self-built scenario, exact micro instance and Brandimarte MK01-MK10 results must be reported separately.
