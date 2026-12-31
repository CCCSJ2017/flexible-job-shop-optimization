# v2.0.0：正常预算重跑、APS 约束、动态调度与 PMC 集成

> 数据性质：主场景为自建合成 FJSP 数据；Brandimarte MK01–MK10 是公开基准。两者在输出和表述上分开，不把公开基准 gap 与自建业务场景结果混写。

## 1. 本次新增模块

运行：

```powershell
python run_v2_upgrade.py
```

输出目录：`outputs_v2/`。

| 模块 | 文件 | 说明 |
|---|---|---|
| 班次/停机窗口 | `src/fjsp_opt/aps_constraints.py`、`aps_constraint_metrics.csv` | 为设备加入班次休息/不可用窗口，并按物料齐套时间延迟工序可开始时间。 |
| 动态调度 | `src/fjsp_opt/dynamic.py`、`dynamic_reschedule_metrics.csv` | 模拟 M02 故障、紧急订单插入、全量重排，并统计换设备数、开始时间偏移和最大偏移。 |
| Greedy-APS 解码器 | `src/fjsp_opt/greedy_aps.py` | 支持跨 Job 选择当前可执行工序，考虑前序、物料释放、设备日历、换型和延期成本，减少仅按 Job 排列解码造成的搜索空间限制。 |
| PMC 订单适配 | `src/fjsp_opt/order_adapter.py`、`integrated_order_metrics.csv` | 读取需求/滚动计划项目导出的生产订单，转换为带产品族工艺路线的 batch jobs。 |
| 主场景汇总 | `main_scenario_metrics.csv`、`main_hybrid_schedule.csv`、`v2_summary.json` | EDD、Greedy-APS、Hybrid-SA-v2 对比，并保存 Hybrid-SA-v2 排程明细。 |

## 2. 正常计算预算下的主场景结果

v0.5.0 产物曾出现 Hybrid-SA 仅运行 1 次迭代、指标与 EDD 完全相同的问题。v2 主场景使用：

- `iterations=3000`
- `restarts=3`
- `local_search_rounds=1`

当前一次确定性主场景运行结果：

| 策略 | Makespan | 总延期（分钟） | 目标值 |
|---|---:|---:|---:|
| EDD | 828.98 | 221.29 | 5458.96 |
| Greedy-APS | 754.26 | 246.17 | 4098.69 |
| Hybrid-SA-v2 | **739.83** | **65.38** | **2113.94** |

相对 EDD，Hybrid-SA-v2：

- Makespan 下降约 **10.8%**；
- 总延期下降约 **70.5%**；
- 综合目标值下降约 **61.3%**。

这是固定合成实例、固定参数和单次运行结果，尚未做多随机种子置信区间，简历中应写“在自建算例上”而不是“在真实工厂验证”。

## 3. 约束与动态场景

- 班次休息约束会拉长 EDD 与 Greedy-APS 的完工时间；在当前参数下，Greedy-APS 并非在所有约束指标上都优于 EDD，说明换型、班次和延期权重之间存在权衡。
- 物料释放约束下，Greedy-APS 的 makespan 为 779.88、总延期为 296.92。
- M02 在 250–370 分钟故障后全量重排：相对原计划有 48 个工序开始时间变化，平均绝对偏移 29.27 分钟、最大偏移 62.57 分钟。
- 插入急单后生成新的完整排程；当前 EDD 重排结果总延期为 666.86，说明急单与设备故障叠加会显著恶化交付。

## 4. PMC/滚动计划集成

若存在：

```text
data/integrated_production_orders.csv
```

runner 会读取前 12 个订单并输出：

- `integrated_order_metrics.csv`
- `integrated_aps_schedule.csv`

当前集成算例中，Greedy-APS 相对 EDD：

- Makespan 从 923.0 降至 857.0，下降约 **7.2%**；
- 总延期从 61.0 降至 16.0，下降约 **73.8%**；
- 综合目标值从 1687.85 降至 1166.15，下降约 **30.9%**。

适配器将订单建模为 batch jobs，当前没有把订单数量逐件映射为真实加工工时，也没有连接 MES；这是文件级、教学型集成。

## 5. 公开基准的表述边界

Brandimarte MK01–MK10 公开基准仍由独立脚本运行：

```powershell
python run_public_fjsp_benchmark.py
```

`outputs/public_benchmark.csv` 是历史低预算 smoke 结果，不能与 `outputs_v2/` 的自建业务主场景合并表述，也不能用主场景改善百分比暗示公开基准达到同等 gap。若更新公开基准，应单独记录迭代次数、运行时间、最优已知解和 gap。

## 6. 测试

```powershell
$env:PYTHONPATH = "src;<Python用户site-packages>"
python -m pytest tests -q
```

当前结果：**15 passed**。

## 7. 简历可用表述（面试可解释版）

> 构建柔性作业车间 APS 排产仿真，实现 EDD、Greedy-APS 与混合模拟退火策略，加入班次停机、物料齐套释放、设备故障、急单插入和重排稳定性指标；在自建算例正常预算下，Hybrid-SA 相对 EDD 的总延期下降约 70.5%、makespan 下降约 10.8%。通过统一生产订单 CSV 与需求预测/滚动计划项目完成文件级集成。
