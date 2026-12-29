# Data Card

## 数据来源

主场景使用自建脱敏仿真数据。公开基准使用 Brandimarte MK01，原始文件来自 SchedulingLab 的 `fjsp-instances` 仓库，来源、参考 makespan 和本地副本位于 `benchmarks/README.md`。

## 主场景规模

- 工件 12 个
- 机器 6 台
- 工序每个工件 7 道，总计 84 道
- 产品族 A、B、C
- 计划窗口 720 分钟
- 每台机器包含一个仿真维护窗口
- 多个工序支持机器选择
- 同族换型 2 分钟，跨族换型 8—12 分钟

## 评测方法

- FCFS、SPT、EDD 和 Hybrid-SA 基线比较
- 固定场景、多随机种子稳健性实验
- 8、10、12、14 个工件的嵌套需求敏感性
- CP-SAT 精确微型实例
- Brandimarte MK01 公开基准
- 解码器与局部搜索消融
- 8、12、16、20 个工件规模实验
- 目标权重敏感性

## 目标函数

```text
10.00 × total_tardiness
+ 0.50 × makespan
+ 0.15 × total_flow_time
+ 0.10 × total_setup_time
+ 8.00 × overtime
+ 12.00 × capacity_overload
```

权重可在 `project_config.json` 中调整。加班和容量超载默认属于软约束，`--enforce-horizon` 只会将设备可用终点加入硬约束校验。

## 使用限制

主场景中的订单、工艺路线、加工时间、设备日历和交期是仿真数据。当前模型没有操作员技能、班次、物料齐套、运输时间、有限缓冲区、批量处理、返工、随机故障和滚动重排。换型矩阵按产品族定义，尚未细化到机器和工艺对。

Brandimarte MK01 用于公开基准比较，主场景中的 setup、维护和交期实验不能直接与公开 makespan 结果混合解释。所有结果都需要经过真实现场数据校准后才能用于生产决策。
