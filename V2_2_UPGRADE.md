# v2.2.0 升级说明：物料约束、动态扰动与 PMC—APS 数据契约

v2.2.0 在 v2.1 的 Greedy-APS、物料齐套周和 CP-SAT 松弛校验基础上，把物料释放时间接入权重搜索，新增 PMC v2.2 齐套表校验/合并、设备故障后的急单插入实验、规模运行时间和多种子汇总。

主场景仍为自建合成数据；项目是**教学型 APS 决策原型和启发式排产实验台**，不是可直接上线的有限产能 APS/MES 系统。

## 1. 主要更新

### 1.1 物料感知 Greedy 权重搜索

- `tune_greedy_aps()` 新增 `material_release` 参数。
- 权重搜索中的每个候选方案都把物料释放时间传给操作级 Greedy 解码器。
- 搜索结果增加 `material_constrained` 标记，避免调参阶段忽略齐套约束、执行阶段再单独加物料造成口径不一致。

PMC 集成实验统一比较：

1. EDD；
2. Greedy-Kitting；
3. Greedy-Tuned-Kitting；
4. 物料延迟 120 分钟后的 Greedy-Kitting。

输出：

- `outputs_v2_2/integrated_kitting_metrics.csv`
- `outputs_v2_2/integrated_kitting_schedule.csv`

当前集成窗口取 PMC 前 12 个已释放订单（完整模式），用于跨项目联调和快速 CI；不是把 180 条周桶 MPS 订单全部展开为分钟级工单。

| 实验 | 策略 | Makespan | 总延期 | 目标值 |
|---|---|---:|---:|---:|
| pmc_kitting | EDD | 2505.83 | 7234.13 | 78692.22 |
| pmc_kitting | Greedy-Kitting | 3059.94 | 8221.80 | 102046.18 |
| pmc_kitting | Greedy-Tuned-Kitting | 2903.57 | 5972.77 | 73593.05 |
| pmc_kitting_delay | Greedy-Kitting+120min | 3173.42 | 8966.17 | 114054.82 |

在这组 PMC 周桶数量缩放和前 12 单窗口下，调参后的 Greedy 目标值和总延期优于未调参 Greedy/EDD；物料延迟 120 分钟后指标恶化。该结果只代表当前合成映射规则。

### 1.2 PMC v2.2 齐套数据契约

新增 `src/fjsp_opt/v2_2.py`：

- `validate_kitting_orders()`：校验订单 ID 唯一、数量为正、release/due/kitting 周顺序和必要字段。
- `merge_kitting_into_orders()`：按 `order_id` 将 PMC 齐套状态和齐套周合并到 APS 订单。
- 对 `future_arrival` 等晚于释放周的齐套结果，以 `kitting_ready_week` 作为物料释放约束。

同步数据：

- `data/integrated_production_orders.csv`：180 条 PMC v2.2 已释放 MPS 订单；
- `data/component_arrivals.csv`：组件到货事件；
- `data/order_kitting.csv`：180 条订单级周粒度齐套状态。

`sync_pmc_orders.py` 新增 `--kitting` 参数，可一键同步三类文件：

```powershell
python sync_pmc_orders.py `
  --orders ..\demand-forecast-rolling-plan\outputs_v2_2\aps_production_orders_v22.csv `
  --arrivals ..\demand-forecast-rolling-plan\outputs_v2_2\component_arrivals_v22.csv `
  --kitting ..\demand-forecast-rolling-plan\outputs_v2_2\order_kitting_v22.csv
```

### 1.3 故障后急单插入与计划稳定性

新增瓶颈设备故障后插入急单 `RUSH-BOTTLENECK` 的动态实验：

- 故障：M02 在 250 min 开始，持续 120 min；
- 急单释放：260 min；
- 对比 EDD 与 Hybrid-SA 的排产结果；
- 输出共同工序数、设备变更数、开始时间变更数、最大/平均开始时间偏移。

输出：

- `outputs_v2_2/bottleneck_rush_metrics.csv`
- `outputs_v2_2/bottleneck_rush_schedule.csv`

完整模式结果：

| 策略 | Makespan | 总延期 | 目标值 | 平均开始偏移(min) |
|---|---:|---:|---:|---:|
| EDD | 1126.93 | 2541.81 | 41375.50 | 273.56 |
| Hybrid-SA | 920.01 | 813.89 | 12505.61 | 205.12 |

Hybrid-SA 在该压力情景下得到更短 makespan 和更低延期，但重排仍改变了大量工序开始时间；稳定性指标说明它不是“最小扰动重排”算法，只是同时记录了扰动程度。

为支持“订单释放晚于原交期”的真实延迟场景，`Job` 校验从 `due_date >= release_time` 放宽为两者非负。晚释放订单可由延期指标表达，而不是在数据构造阶段直接报错。

### 1.4 多种子和规模运行时间

完整模式使用 seeds `2026/2027/2028`，输出：

- `multi_seed_metrics.csv`
- `multi_seed_summary.csv`

三种子均值：

| 策略 | Makespan 均值 | 总延期均值 | 目标值均值 |
|---|---:|---:|---:|
| EDD | 823.27 | 207.79 | 5243.93 |
| Greedy-APS | 760.74 | 328.63 | 5034.27 |
| Hybrid-SA | 746.06 | 108.95 | 2692.25 |

相对 EDD，Hybrid-SA 平均 makespan 下降约 **9.4%**，总延期下降约 **47.6%**。Greedy-APS 的 makespan 更短，但总延期高于 EDD，说明单一效率目标不能替代交期目标权重。

规模实验输出 `scale_runtime.csv`：

- 100 个订单、700 道工序时，EDD 约 0.64 s；
- 同规模 Greedy-APS 约 22.27 s。

这说明操作级空闲段插入解码器更接近可执行调度，但计算复杂度明显高于简单派工规则；当前实现不适合直接声称满足大规模实时 APS 性能要求。

## 2. 精确解口径

`v22_summary.json` 明确记录：CP-SAT 精确 gap 只适用于**置零换型时间并移除维护窗口后的松弛小算例**。它不代表完整换型、维护、物料和班次约束模型的全局最优 gap。

## 3. 复现与测试

```powershell
$env:PYTHONPATH = "src;C:\Users\寄晴\AppData\Roaming\Python\Python311\site-packages"
python run_v22_upgrade.py
python -m pytest -q
```

快速模式：

```powershell
python run_v22_upgrade.py --quick
```

本地测试结果：

```text
19 passed
```

工程文件：

- `Dockerfile`、`.dockerignore`
- GitHub Actions 增加 `python run_v22_upgrade.py --quick`
- `pyproject.toml` 版本升级至 `2.2.0`

## 4. 仍未解决的模型边界

1. Hybrid-SA 仍是“工件排列 + 设备选择”编码，Greedy 是操作级事件解码器；尚未重构为完整 OS/MS 操作序列染色体。
2. 未建模工人技能、班次人数、工装、模具、夹具、搬运能力和线边仓容量。
3. PMC 周桶订单到分钟级工序、批量和提前期的映射是教学缩放规则，不是真实工艺提前期。
4. PMC 齐套为周粒度 FIFO 分配，不是采购单、工单、批次和序列号级 pegging。
5. 动态急单实验是预设扰动，不是从 MES 实时事件流触发的闭环重调度服务。
6. 100 单规模下 Greedy 运行时间较长，尚未做增量调度、索引优化或求解器服务化。

## 5. 面试可讲法

> “v2.2 我把 PMC 的齐套结果真正接到 APS 解码器和权重搜索里，并做了设备故障后插急单的动态重排实验，同时输出计划稳定性和规模运行时间。三种子下 Hybrid-SA 相比 EDD 的平均 makespan 降约 9.4%、延期降约 47.6%，但我会说明 SA 编码仍不是完整操作序列染色体，CP-SAT gap 也只来自松弛小算例；100 单 Greedy 约 22 秒，所以它是原型验证，不是已达到实时生产级性能的 APS 系统。”
