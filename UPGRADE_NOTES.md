# 第三版项目升级说明

## 版本

0.3.0

## 已完成改动

### 精确模型和公开基准

- 新增 OR-Tools CP-SAT 小规模模型
- 微型实例使用完整工序时间、机器选择、工序前置和机器不重叠约束求解全局最优
- Bundled Brandimarte MK01-MK10 公开 FJSP 实例和来源说明
- 输出 CP-SAT 参考解与 Hybrid-SA 的公开 makespan 差距

### 解码器和优化器

- 增加保守空闲段插入解码
- 增加局部搜索开关和轮数配置
- 优化器保留 EDD 可行解，低预算运行不会返回更差的目标值
- 目标权重支持配置和敏感性实验
- 支持硬计划窗口校验

### 实验设计

- 主实验和稳健性实验统一迭代与重启预算
- 稳健性报告增加中位数、95% 置信区间和胜率
- 新增解码器与局部搜索消融
- 新增 8、12、16、20 工件规模实验
- 新增目标权重敏感性实验
- 需求敏感性继续使用同一源场景的嵌套前缀

### 工程化

- 新增 `project_config.json`
- 新增 `fjsp-opt` 命令行入口和 `python -m fjsp_opt`
- 新增 `requirements-lock.txt`
- 新增 GitHub Actions CI
- 新增公开数据加载测试、CP-SAT 测试和空闲段解码测试
- 版本升级到 0.3.0

## 边界

主场景仍然是仿真数据。空闲段插入采用保守策略，完整事件级重排还需要更强的调度模型。公开基准扩展为 Brandimarte MK01-MK10 实例集，进一步的算法研究需要批量加载 MK01—MK10 并报告排名、运行时间和统计结果。

## 0.4.0

- Added scenario-structure validation for machines, jobs, operations, dates, maintenance and setup costs.
- Added a benchmark protocol that separates self-built, exact micro and public MK01 results.
- Added an evidence-boundary audit document.
