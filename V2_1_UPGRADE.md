# Flexible Job Shop / APS v2.1：动态调度、齐套约束、PMC 集成与求解质量校验

## 版本定位

v2.1 在 v2.0 的 FJSP 建模、EDD/Greedy/Hybrid-SA 对比和 PMC 文件级集成基础上，继续向 APS/生产调度岗位关注的方向增强：

- 透明的操作级 Greedy-APS 与权重网格搜索；
- 设备故障/紧急订单下的动态重调度；
- 物料齐套释放时间和班次/日历能力指标；
- PMC 订单数量到加工工时的批量缩放；
- 与小规模 CP-SAT 精确解的 objective gap；
- PMC v2.1 订单、`kitting_ready_week` 和到货记录同步。

本项目仍是**自建合成 FJSP/APS 场景与教学型调度原型**。Brandimarte 等公开基准只用于算法测试，和主业务场景分开表述，不代表真实工厂结果。

## 主要代码变化

- `src/fjsp_opt/order_adapter.py`
  - `orders_to_scenario()` 返回 `(scenario, job_to_order, material_release_by_job)`。
  - 支持读取 `kitting_ready_week` 作为物料齐套释放时间。
  - 支持按 `quantity / standard_batch_size` 缩放工艺时间，默认关闭以保持旧测试口径。
- `src/fjsp_opt/greedy_aps.py`
  - 新增 `tune_greedy_aps()`，对换型权重和延期权重做确定性小网格搜索。
- `src/fjsp_opt/dynamic.py`
  - 新增 `replay_fixed_machine_sequences()`，实现保持原机器顺序的右移式重排对照。
- `sync_pmc_orders.py`
  - 将 PMC 的 APS 订单和组件到货 CSV 同步到 `data/`。
- `run_v21_upgrade.py`
  - 一键生成主场景、权重搜索、约束指标、动态调度、PMC 集成、小算例 gap 和 JSON 摘要。

## 主场景结果

正常计算预算：`3000 iterations × 3 restarts × 1 local search round`。

| 策略 | Makespan | 总延期 | 目标值 |
|---|---:|---:|---:|
| EDD | 828.98 | 221.29 | 5,458.96 |
| Greedy-APS | 754.26 | 246.17 | 4,098.69 |
| Greedy-APS-Tuned | 754.26 | 246.17 | 4,098.69 |
| Hybrid-SA-v2.1 | 739.83 | 65.38 | 2,113.94 |

相对 EDD：

- Hybrid-SA-v2.1 Makespan 下降 **10.75%**；
- 总延期下降 **70.46%**；
- 综合目标值下降 **61.28%**。
- Greedy-APS 综合目标值下降 **24.92%**，但总延期略高于 EDD，说明它主要改善了换型/完成时间代理目标，不能表述为所有交付指标均占优。

权重网格在当前主场景上没有产生不同排程，说明该 Greedy 规则对这组权重不敏感；输出保留该负结果，不把“调参”包装成显著优化。

## 小规模精确解对照

在内置小算例上调用 CP-SAT（若环境安装了 OR-Tools）：

| 策略 | Makespan | 目标值 | 相对 CP-SAT 的 objective gap |
|---|---:|---:|---:|
| CP-SAT | 43.0 | 41.3 | 0.00% |
| EDD | 52.0 | 96.7 | 134.14% |
| Greedy-APS | 46.0 | 42.2 | 2.18% |
| Hybrid-SA-v2.1 | 45.0 | 41.7 | 0.97% |

该结果只说明在这个极小算例上启发式解接近精确目标值，不能外推为大规模问题的最优性差距。若运行环境没有 OR-Tools，runner 会把状态写入 `v21_summary.json`，不会让整个实验失败。

## 动态调度场景

v2.1 输出设备故障和紧急订单扰动，并比较全量重生成与固定顺序右移：

| 故障恢复策略 | Makespan | 总延期 | 目标值 | 最大开始时间偏移 |
|---|---:|---:|---:|---:|
| 全量 EDD 重排 | 885.99 | 459.67 | 10,047.91 | 62.57 分钟 |
| 固定顺序右移 | 925.76 | 697.21 | 13,565.79 | 100.00 分钟 |

在该合成故障场景中，全量重排相对固定顺序右移：

- Makespan 低 **4.30%**；
- 总延期低 **34.07%**；
- 目标值低 **25.93%**。

同时输出 `machine_changed`、`start_time_changed`、最大/平均开始时间偏移等稳定性指标，用于讨论“重排优化”和“计划冻结/车间稳定性”的权衡。

## 物料齐套、班次与 PMC 集成

PMC v2.1 同步了 173 条周粒度订单；APS runner 默认取前 12 条订单做细粒度排程，并启用：

- `quantity_time_scaling=True`；
- `standard_batch_size=50`；
- `kitting_ready_week` 物料释放约束；
- 前 3 个 job 额外延迟 120 分钟的齐套延迟压力情景。

集成指标：

| 集成情景/策略 | Makespan | 总延期 | 目标值 |
|---|---:|---:|---:|
| PMC 订单 + EDD | 2,102.8 | 7,412.2 | 77,110.83 |
| PMC 订单 + Greedy-APS-Kitting | 2,433.8 | 3,980.6 | 44,039.55 |
| PMC 订单 + Greedy-APS-Tuned | 2,433.8 | 3,922.2 | 43,446.79 |
| 齐套延迟 120 分钟 + Greedy | 2,567.4 | 5,007.4 | 56,629.46 |

Greedy-APS-Kitting 相对 EDD：

- 综合目标值下降 **42.89%**；
- 总延期下降 **46.30%**；
- 但 Makespan 上升 **15.74%**。这是因为目标函数同时惩罚延期、换型和占用，不能只凭 Makespan 判断策略优劣。

齐套延迟 120 分钟使该组订单的 Greedy 目标值上升约 **28.59%**、Makespan 上升约 **5.49%**，体现物料不到位对排程的传导影响。

## 输出文件

`outputs_v2_1/`：

- `main_scenario_metrics.csv`
- `greedy_weight_search.csv`
- `main_hybrid_schedule.csv`
- `aps_constraint_metrics.csv`
- `dynamic_reschedule_metrics.csv`
- `dynamic_reschedule.csv`
- `integrated_order_metrics.csv`
- `integrated_aps_schedule.csv`
- `small_exact_gap.csv`
- `v21_summary.json`

## 复现

```powershell
python sync_pmc_orders.py `
  --orders ..\demand-forecast-rolling-plan\outputs_v2_1\aps_production_orders_v21.csv `
  --arrivals ..\demand-forecast-rolling-plan\outputs_v2_1\component_arrivals.csv

python run_v21_upgrade.py
python run_v21_upgrade.py --quick
pytest -q
```

公开基准仍单独运行：

```powershell
python run_public_fjsp_benchmark.py --iterations 3000 --restarts 3
```

## 已知技术限制（面试应主动说明）

1. **染色体编码尚未完全重构为操作级序列。**Hybrid-SA 的主搜索仍以全局 Job 排列和设备选择编码为主；`Greedy-APS` 是操作级事件解码，但还没有与 SA 的操作序列邻域完全统一。因此不能声称已经实现完整的操作级 FJSP 元启发式编码。
2. **班次模型是有限日历/不可用时间与加班指标**，尚未建模多技能工人、工装夹具、人员排班和模具约束。
3. **物料齐套来自 PMC 周桶输出**，时间粒度为周；120 分钟延迟是额外压力测试，不是真实供应商到货时刻。
4. **集成排程只取前 12 条订单做细粒度演示**，173 条订单尚未全部展开为工序级大规模排程。
5. 所有主场景数字来自自建合成数据；CP-SAT gap 仅针对小算例，不能代表大规模工业 APS 求解效果。

## 简历可用表述

> “实现了带物料齐套释放、换型时间、班次日历和设备故障重排的 FJSP/APS 仿真；用操作级 Greedy 规则作为透明基线，并与 Hybrid-SA、EDD 和小规模 CP-SAT 对照。PMC 周度订单经数量-工时缩放后进入工序排程，实验显示齐套延迟会显著推高延期与综合成本。”

不能表述为“已在工厂上线 APS”“求解效率达到商业 APS 水平”或“所有指标均显著优于其他算法”。
