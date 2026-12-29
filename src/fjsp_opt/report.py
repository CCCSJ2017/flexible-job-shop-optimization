from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Patch, Rectangle

from .data import build_micro_scenario, build_scenario, subset_scenario, write_scenario
from .evaluation import (
    run_ablation_experiment,
    run_robustness_experiment,
    run_public_benchmark,
    run_public_benchmark_suite,
    run_scale_experiment,
    run_weight_sensitivity,
)
from .exact import solve_micro_exact
from .metrics import calculate_metrics, machine_load_records, operation_records, resolve_weights
from .optimizer import optimize_schedule
from .schemas import Schedule, Scenario
from .scheduler import dispatch_schedule, validate_schedule


FAMILY_COLORS = {"A": "#2c7fb8", "B": "#e08e3c", "C": "#6fae7b"}


def _ensure_figures(output_dir: Path) -> Path:
    figures = output_dir / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    return figures


def _plot_gantt(output_dir: Path, scenario: Scenario, schedule: Schedule, filename: str) -> None:
    fig, ax = plt.subplots(figsize=(14, 7))
    machine_index = {machine.machine_id: index for index, machine in enumerate(scenario.machines)}
    for operation in sorted(schedule.operations.values(), key=lambda item: (machine_index[item.machine_id], item.setup_start)):
        y = machine_index[operation.machine_id]
        color = FAMILY_COLORS.get(operation.product_family, "#777777")
        if operation.setup_time > 0:
            ax.add_patch(
                Rectangle(
                    (operation.setup_start, y - 0.32),
                    operation.setup_time,
                    0.64,
                    facecolor="#d9d9d9",
                    edgecolor="white",
                    linewidth=0.7,
                    hatch="//",
                )
            )
        ax.add_patch(
            Rectangle(
                (operation.start, y - 0.32),
                operation.processing_time,
                0.64,
                facecolor=color,
                edgecolor="white",
                linewidth=0.7,
            )
        )
        if operation.processing_time >= 14:
            ax.text(
                operation.start + operation.processing_time / 2,
                y,
                operation.operation_id,
                ha="center",
                va="center",
                fontsize=7,
                color="white",
                fontweight="bold",
            )
    ax.set_yticks(range(len(scenario.machines)))
    ax.set_yticklabels([machine.name for machine in scenario.machines])
    max_end = max((operation.end for operation in schedule.operations.values()), default=scenario.horizon)
    ax.set_xlim(0, max(max_end * 1.03, scenario.horizon))
    ax.set_ylim(-0.7, len(scenario.machines) - 0.3)
    ax.set_xlabel("Time (min)")
    ax.set_title(f"{schedule.name} schedule Gantt chart")
    ax.grid(axis="x", alpha=0.25)
    ax.legend(
        handles=[
            Patch(facecolor=FAMILY_COLORS[family], label=f"Product family {family}")
            for family in FAMILY_COLORS
        ] + [Patch(facecolor="#d9d9d9", hatch="//", label="Setup")],
        loc="upper right",
    )
    fig.subplots_adjust(left=0.12, right=0.98, top=0.90, bottom=0.12)
    fig.savefig(output_dir / "figures" / filename, dpi=180)
    plt.close(fig)


def _plot_metrics(output_dir: Path, metrics_frame: pd.DataFrame) -> None:
    metrics = [
        ("total_tardiness", "Total tardiness (min)"),
        ("makespan", "Makespan (min)"),
        ("tardy_jobs", "Tardy jobs"),
        ("average_flow_time", "Average flow time (min)"),
    ]
    colors = ["#9ecae1", "#fdae6b", "#74c476", "#2c7fb8"]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    for axis, (column, title) in zip(axes.flat, metrics):
        bars = axis.bar(metrics_frame["layout"], metrics_frame[column], color=colors[: len(metrics_frame)])
        axis.set_title(title)
        axis.tick_params(axis="x", rotation=25)
        axis.grid(axis="y", alpha=0.25)
        for bar in bars:
            axis.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                f"{bar.get_height():.1f}",
                ha="center",
                va="bottom",
                fontsize=8,
            )
    fig.suptitle("Dispatching baselines versus hybrid simulated annealing")
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "metrics_comparison.png", dpi=180)
    plt.close(fig)


def _plot_machine_loads(output_dir: Path, machine_frame: pd.DataFrame) -> None:
    selected = machine_frame[machine_frame["layout"].isin(["EDD", "Hybrid-SA"])].copy()
    pivot = selected.pivot(index="machine_id", columns="layout", values="utilization").fillna(0)
    fig, ax = plt.subplots(figsize=(10, 5.6))
    pivot.plot(kind="bar", ax=ax, color={"EDD": "#e08e3c", "Hybrid-SA": "#2c7fb8"})
    ax.axhline(1.0, color="#444444", linestyle="--", linewidth=1.2, label="100% utilization")
    ax.set_ylabel("Utilization")
    ax.set_xlabel("Machine")
    ax.set_title("Machine load and bottleneck comparison")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "machine_loads.png", dpi=180)
    plt.close(fig)


def _completion_by_job(scenario: Scenario, schedule: Schedule) -> pd.DataFrame:
    rows = []
    for job in scenario.jobs:
        completion = max(schedule.operations[operation.operation_id].end for operation in job.operations)
        rows.append(
            {
                "job_id": job.job_id,
                "family": job.product_family,
                "completion": completion,
                "due_date": job.due_date,
                "tardiness": max(0.0, completion - job.due_date),
            }
        )
    return pd.DataFrame(rows).sort_values("job_id")


def _plot_due_dates(output_dir: Path, scenario: Scenario, schedule: Schedule) -> None:
    frame = _completion_by_job(scenario, schedule)
    fig, ax = plt.subplots(figsize=(12, 5.6))
    x = range(len(frame))
    ax.bar([value - 0.18 for value in x], frame["completion"], width=0.36, label="Completion", color="#2c7fb8")
    ax.bar([value + 0.18 for value in x], frame["due_date"], width=0.36, label="Due date", color="#e08e3c")
    ax.set_xticks(list(x))
    ax.set_xticklabels(frame["job_id"])
    ax.set_ylabel("Time (min)")
    ax.set_title("Optimized completion time versus due date")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "due_date_achievement.png", dpi=180)
    plt.close(fig)


def _plot_trace(output_dir: Path, trace: list[dict[str, float]]) -> None:
    frame = pd.DataFrame(trace)
    if frame.empty:
        return
    fig, ax = plt.subplots(figsize=(10, 5.4))
    for restart, group in frame.groupby("restart"):
        ax.plot(group["iteration"], group["best_local_objective"], label=f"Restart {int(restart)}")
    ax.set_xlabel("Iteration")
    ax.set_ylabel("Best objective")
    ax.set_title("Simulated-annealing optimization trace")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "optimization_trace.png", dpi=180)
    plt.close(fig)


def _plot_sensitivity(output_dir: Path, frame: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))
    axes[0].plot(frame["job_count"], frame["edd_tardiness"], marker="o", label="EDD")
    axes[0].plot(frame["job_count"], frame["optimized_tardiness"], marker="s", label="Hybrid-SA")
    axes[0].set_title("Total tardiness under demand growth")
    axes[0].set_xlabel("Job count")
    axes[0].set_ylabel("Tardiness (min)")
    axes[0].legend()
    axes[0].grid(alpha=0.25)
    axes[1].plot(frame["job_count"], frame["edd_tardy_jobs"], marker="o", label="EDD")
    axes[1].plot(frame["job_count"], frame["optimized_tardy_jobs"], marker="s", label="Hybrid-SA")
    axes[1].set_title("Tardy jobs under demand growth")
    axes[1].set_xlabel("Job count")
    axes[1].set_ylabel("Tardy jobs")
    axes[1].legend()
    axes[1].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "demand_sensitivity.png", dpi=180)
    plt.close(fig)


def _exact_micro_benchmark(
    seed: int,
    weights: Mapping[str, float] | None = None,
) -> tuple[pd.DataFrame, str, int]:
    scenario = build_micro_scenario(seed=seed)
    exact, solver_name, search_count = solve_micro_exact(scenario)
    heuristic = optimize_schedule(
        scenario,
        seed=seed + 50_000,
        iterations=600,
        restarts=1,
        weights=weights,
        local_search_rounds=3,
        use_gaps=True,
    )
    rows = []
    for schedule in (exact, heuristic):
        metrics = calculate_metrics(scenario, schedule, weights=weights)
        rows.append(
            {
                "layout": schedule.name,
                "solver": solver_name if schedule.name == "Exact-CP-SAT" else "Hybrid-SA",
                "objective": metrics.objective,
                "makespan": metrics.makespan,
                "total_tardiness": metrics.total_tardiness,
                "tardy_jobs": metrics.tardy_jobs,
                "average_flow_time": metrics.average_flow_time,
                "valid": not validate_schedule(scenario, schedule),
            }
        )
    frame = pd.DataFrame(rows)
    exact_objective = float(frame.loc[frame["layout"] == "Exact-CP-SAT", "objective"].iloc[0])
    heuristic_objective = float(frame.loc[frame["layout"] == "Hybrid-SA", "objective"].iloc[0])
    frame["optimality_gap_pct"] = 0.0
    frame.loc[frame["layout"] == "Hybrid-SA", "optimality_gap_pct"] = (
        (heuristic_objective - exact_objective) / max(abs(exact_objective), 1.0) * 100.0
    )
    frame["search_states"] = search_count
    frame["optimality_scope"] = "global_micro_instance" if solver_name == "CP-SAT" else "decoder_state_space"
    return frame, solver_name, search_count


def _write_report(
    output_dir: Path,
    scenario: Scenario,
    metrics_frame: pd.DataFrame,
    validation: dict[str, list[str]],
    sensitivity: pd.DataFrame,
    robustness_summary: pd.DataFrame,
    exact_benchmark: pd.DataFrame,
    robustness_seed_count: int,
    ablation: pd.DataFrame,
    scale: pd.DataFrame,
    weight_sensitivity: pd.DataFrame,
    public_benchmark: pd.DataFrame,
    exact_solver_name: str,
    weights: Mapping[str, float],
    config: dict[str, Any],
) -> None:
    edd = metrics_frame.loc[metrics_frame["layout"] == "EDD"].iloc[0]
    optimized = metrics_frame.loc[metrics_frame["layout"] == "Hybrid-SA"].iloc[0]
    tardiness_change = (edd["total_tardiness"] - optimized["total_tardiness"]) / max(edd["total_tardiness"], 1.0) * 100
    makespan_change = (edd["makespan"] - optimized["makespan"]) / max(edd["makespan"], 1.0) * 100
    lines = [
        "# 柔性车间智能排产优化报告",
        "",
        f"场景：**{scenario.name}**  ",
        f"工件数：**{len(scenario.jobs)}**  ",
        f"机器数：**{len(scenario.machines)}**  ",
        f"计划窗口：**{scenario.horizon:.0f} 分钟**  ",
        "",
        "## 项目结论",
        "",
        f"在当前自建仿真场景下，Hybrid-SA 相比 EDD 基线将总延期由 **{edd['total_tardiness']:.2f} 分钟**降至 **{optimized['total_tardiness']:.2f} 分钟**，变化为 **{tardiness_change:.1f}%**。最大完工时间由 **{edd['makespan']:.2f} 分钟**变为 **{optimized['makespan']:.2f} 分钟**，变化为 **{makespan_change:.1f}%**。",
        "",
        "优化目标同时考虑延期、最大完工时间、总流程时间、换型时间、加班和设备容量超载。优化器对工件优先级和机器选择进行搜索，排程生成器在每次解码后重新检查工序前置关系、机器不重叠和维护窗口。",
        "",
        "目标权重："
        + ", ".join(f"{name}={value:g}" for name, value in weights.items())
        + "。加班和容量超载作为软约束计入目标值。",
        "",
        "## 基线与优化结果",
        "",
        "| 方案 | 最大完工 | 总延期 | 延期工件 | 平均流程时间 | 换型时间 | 容量超载 | 瓶颈机器 | 瓶颈利用率 |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for _, row in metrics_frame.iterrows():
        lines.append(
            f"| {row['layout']} | {row['makespan']:.2f} | {row['total_tardiness']:.2f} | {int(row['tardy_jobs'])} | {row['average_flow_time']:.2f} | {row['total_setup_time']:.2f} | {row['capacity_overload']:.2f} | {row['bottleneck_machine']} | {row['bottleneck_utilization'] * 100:.1f}% |"
        )
    lines.extend(["", "## 约束校验", ""])
    for name, messages in validation.items():
        lines.append(f"- {name}：{messages or '通过'}")
    lines.extend(
        [
            "",
            "## 算法流程",
            "",
            "1. 生成含机器可选集合、工件释放时间、交期和工艺路线的柔性车间数据。",
            "2. 使用 FCFS、SPT 和 EDD 生成可行派工基线。",
            "3. 用工件优先级排列和机器选择构成优化状态。",
            "4. 通过交换工件、插入工件和修改机器选择生成邻域。",
            "5. 使用模拟退火接受部分劣解，降低局部最优风险。",
            "6. 用带保守空闲段插入的排程解码器生成时间表，并校验工艺、机器和维护约束。",
            "",
            "## 需求敏感性",
            "",
            "需求敏感性实验改变工件数量，观察交期压力和延期变化。",
            "",
            "| 工件数 | EDD 延期 | 优化延期 | EDD 延期工件 | 优化延期工件 |",
            "|---:|---:|---:|---:|---:|",
        ]
    )
    for _, row in sensitivity.iterrows():
        lines.append(
            f"| {int(row['job_count'])} | {row['edd_tardiness']:.2f} | {row['optimized_tardiness']:.2f} | {int(row['edd_tardy_jobs'])} | {int(row['optimized_tardy_jobs'])} |"
        )
    lines.extend(
        [
            "",
            "## 多随机种子稳健性",
            "",
            f"在固定场景数据上使用 {robustness_seed_count} 个随机种子重复优化，所有种子使用同一组迭代和重启预算。报告均值、标准差、95% 置信区间和优于 EDD 的比例。",
            "",
            "| 指标 | EDD | 优化均值 | 中位数 | 标准差 | 95% 区间 | 平均改善 | 优于 EDD 比例 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for _, row in robustness_summary.iterrows():
        lines.append(
            f"| {row['metric']} | {row['edd_value']:.2f} | {row['optimized_mean']:.2f} | {row['optimized_median']:.2f} | {row['optimized_std']:.2f} | [{row['ci95_low']:.2f}, {row['ci95_high']:.2f}] | {row['mean_improvement_pct']:.1f}% | {row['optimized_better_rate'] * 100:.0f}% |"
        )
    lines.extend(
        [
            "",
            "## 小规模精确基准",
            "",
            f"使用 {exact_solver_name} 对一个 4 工件、3 工序的零换型微型场景求解，得到完整 CP-SAT 模型下的全局最优参考。",
            "",
            "| 方案 | 求解器 | 目标值 | 最大完工 | 总延期 | 延期工件 | 最优性差距 | 约束有效 |",
            "|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for _, row in exact_benchmark.iterrows():
        lines.append(
            f"| {row['layout']} | {row['solver']} | {row['objective']:.2f} | {row['makespan']:.2f} | {row['total_tardiness']:.2f} | {int(row['tardy_jobs'])} | {row['optimality_gap_pct']:.2f}% | {'是' if row['valid'] else '否'} |"
        )
    lines.extend(
        [
            "",
            "## 公开 Brandimarte MK01-MK10 基准",
            "",
            "这些实例来自公开 FJSP 数据集。项目在固定随机种子下运行 Hybrid-SA，并将有公开最优值的实例与最优值比较，将其余实例与公开上界比较。",
            "",
            "| 实例 | 种子 | 最大完工 | 参考值 | 参考类型 | 差距 | 约束有效 |",
            "|---|---:|---:|---:|---|---:|---|",
        ]
    )
    for _, row in public_benchmark.iterrows():
        lines.append(
            f"| {row['instance']} | {row['seed']} | {row['makespan']:.2f} | {row['known_makespan']:.2f} | {row['reference_type']} | {row['gap_vs_known_pct']:.2f}% | {'是' if row['valid'] else '否'} |"
        )
    lines.extend(["", "## 算法消融", "", "| 配置 | 目标值 | 总延期 | 最大完工 | 运行时间 | 约束有效 |", "|---|---:|---:|---:|---:|---|"])
    for _, row in ablation.iterrows():
        lines.append(
            f"| {row['configuration']} | {row['objective']:.2f} | {row['total_tardiness']:.2f} | {row['makespan']:.2f} | {row['runtime_sec']:.2f}s | {'是' if row['valid'] else '否'} |"
        )
    lines.extend(["", "## 规模与运行时间", "", "| 工件数 | 平均运行时间 | 平均目标改善 | 平均延期 | 有效率 |", "|---:|---:|---:|---:|---:|"])
    for job_count, group in scale.groupby("job_count"):
        lines.append(
            f"| {int(job_count)} | {group['runtime_sec'].mean():.2f}s | {group['objective_improvement_pct'].mean():.1f}% | {group['optimized_tardiness'].mean():.2f} | {group['valid'].mean() * 100:.0f}% |"
        )
    lines.extend(["", "## 目标权重敏感性", "", "| 权重方案 | 目标值 | 总延期 | 延期工件 | 最大完工 | 换型 | 加班 | 容量超载 |", "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for _, row in weight_sensitivity.iterrows():
        lines.append(
            f"| {row['profile']} | {row['objective']:.2f} | {row['total_tardiness']:.2f} | {int(row['tardy_jobs'])} | {row['makespan']:.2f} | {row['total_setup_time']:.2f} | {row['overtime']:.2f} | {row['capacity_overload']:.2f} |"
        )
    lines.extend(
        [
            "",
            "## 建模假设与限制",
            "",
            "- 订单、工艺路线、加工时间和设备维护窗口是自建仿真数据。",
            "- 当前模型使用单台机器、单个工件工序的串行排程生成器，没有建模操作员共享、批量运输和有限缓冲区阻塞。",
            "- 真实部署需要替换为 MES 订单、BOM/工艺路线、设备日历、标准工时、换型矩阵和交期数据。",
            "- 仿真结果用于展示方法和代码可复现性，不能直接表述为工厂降本或交付改善。",
            "- 主场景允许加班并通过目标函数惩罚，若现场禁止加班，应将 overtime 改为硬约束。",
            "- 多随机种子实验固定场景数据，只改变优化器随机种子。",
            "- CP-SAT 精确基准使用零换型微型场景，主场景仍使用启发式优化。",
            "- 规模实验用于运行时间趋势，不能替代公开标准基准上的统计结论。",
            "- Brandimarte MK01-MK10 的公开最优值和上界来自 bundled benchmark metadata 文件。",
            "",
            "## 输出文件",
            "",
            "- scenario.json 场景数据",
            "- metrics_comparison.csv 基线和优化指标",
            "- optimized_schedule.csv 优化排程明细",
            "- machine_loads.csv 机器负荷和利用率",
            "- optimizer_trace.csv 模拟退火优化轨迹",
            "- sensitivity_analysis.csv 需求敏感性实验",
            "- robustness_results.csv 多随机种子明细",
            "- robustness_summary.csv 多随机种子汇总",
            "- exact_micro_benchmark.csv 小规模精确基准",
            "- public_benchmark.csv 公开 Brandimarte MK01-MK10 基准",
            "- ablation_results.csv 算法消融实验",
            "- scale_benchmark.csv 规模与运行时间实验",
            "- weight_sensitivity.csv 目标权重敏感性",
            "- figures/ 甘特图、负荷图、交期图和敏感性图",
        ]
    )
    (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")



def _plot_ablation(output_dir: Path, frame: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(10, 5.2))
    bars = ax.bar(frame["configuration"], frame["objective"], color="#2c7fb8")
    ax.set_ylabel("Objective")
    ax.set_title("Ablation of decoder and local search")
    ax.tick_params(axis="x", rotation=25)
    for bar in bars:
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), f"{bar.get_height():.0f}", ha="center", va="bottom", fontsize=8)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "ablation.png", dpi=180)
    plt.close(fig)


def _plot_scale(output_dir: Path, frame: pd.DataFrame) -> None:
    grouped = frame.groupby("job_count", as_index=False).agg(
        runtime_sec=("runtime_sec", "mean"),
        objective_improvement_pct=("objective_improvement_pct", "mean"),
    )
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))
    axes[0].plot(grouped["job_count"], grouped["runtime_sec"], marker="o")
    axes[0].set_title("Runtime growth")
    axes[0].set_xlabel("Job count")
    axes[0].set_ylabel("Seconds")
    axes[1].plot(grouped["job_count"], grouped["objective_improvement_pct"], marker="s", color="#e08e3c")
    axes[1].set_title("Average objective improvement")
    axes[1].set_xlabel("Job count")
    axes[1].set_ylabel("Improvement (%)")
    for axis in axes:
        axis.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_dir / "figures" / "scale_benchmark.png", dpi=180)
    plt.close(fig)


def run_report(
    scenario: Scenario,
    baselines: dict[str, Schedule],
    optimized: Schedule,
    output_dir: Path,
    seed: int,
    robustness_seed_count: int = 5,
    robustness_iterations: int = 600,
    robustness_restarts: int = 1,
    local_search_rounds: int = 3,
    use_gaps: bool = True,
    sensitivity_iterations: int = 300,
    ablation_iterations: int = 250,
    scale_iterations: int = 180,
    scale_seed_count: int = 2,
    weight_iterations: int = 250,
    public_iterations: int = 1800,
    public_restarts: int = 3,
    weights: Mapping[str, float] | None = None,
    enforce_horizon: bool = False,
    config: dict[str, Any] | None = None,
    public_benchmark_enabled: bool = True,
) -> dict[str, Any]:
    if robustness_seed_count < 1 or scale_seed_count < 1:
        raise ValueError("seed counts must be at least 1")
    resolved_weights = resolve_weights(weights)
    output_dir.mkdir(parents=True, exist_ok=True)
    _ensure_figures(output_dir)
    write_scenario(output_dir / "scenario.json", scenario)

    schedules = list(baselines.values()) + [optimized]
    validation = {
        schedule.name: validate_schedule(scenario, schedule, enforce_horizon=enforce_horizon)
        for schedule in schedules
    }
    if validation[optimized.name]:
        raise ValueError(f"Optimized schedule is invalid: {validation[optimized.name]}")

    metrics_rows = [asdict(calculate_metrics(scenario, schedule, weights=resolved_weights)) for schedule in schedules]
    metrics_frame = pd.DataFrame(metrics_rows)
    metrics_frame.to_csv(output_dir / "metrics_comparison.csv", index=False)
    pd.DataFrame(operation_records(scenario, optimized)).to_csv(output_dir / "optimized_schedule.csv", index=False)
    pd.DataFrame(operation_records(scenario, baselines["EDD"])).to_csv(output_dir / "edd_schedule.csv", index=False)
    pd.DataFrame(machine_load_records(scenario, schedules)).to_csv(output_dir / "machine_loads.csv", index=False)
    pd.DataFrame(optimized.trace).to_csv(output_dir / "optimizer_trace.csv", index=False)

    robustness_seeds = tuple(seed + offset for offset in range(robustness_seed_count))
    robustness_results, robustness_summary = run_robustness_experiment(
        scenario,
        seeds=robustness_seeds,
        iterations=robustness_iterations,
        restarts=robustness_restarts,
        weights=resolved_weights,
        local_search_rounds=local_search_rounds,
        use_gaps=use_gaps,
    )
    robustness_results.to_csv(output_dir / "robustness_results.csv", index=False)
    robustness_summary.to_csv(output_dir / "robustness_summary.csv", index=False)

    source_due_date = scenario.jobs[0].due_date if scenario.jobs else 550.0
    sensitivity_source = build_scenario(
        seed=seed + 100,
        job_count=14,
        horizon=scenario.horizon,
        due_date_start=source_due_date,
    )
    sensitivity_rows: list[dict[str, float]] = []
    for job_count in (8, 10, 12, 14):
        sensitivity_scenario = subset_scenario(sensitivity_source, job_count)
        edd_schedule = dispatch_schedule(sensitivity_scenario, rule="EDD", use_gaps=use_gaps)
        optimized_schedule = optimize_schedule(
            sensitivity_scenario,
            seed=seed + 10_000 + job_count,
            iterations=sensitivity_iterations,
            restarts=robustness_restarts,
            local_search_rounds=local_search_rounds,
            use_gaps=use_gaps,
        )
        edd_metrics = calculate_metrics(sensitivity_scenario, edd_schedule, weights=resolved_weights)
        optimized_metrics = calculate_metrics(sensitivity_scenario, optimized_schedule, weights=resolved_weights)
        sensitivity_rows.append(
            {
                "job_count": float(job_count),
                "edd_tardiness": edd_metrics.total_tardiness,
                "optimized_tardiness": optimized_metrics.total_tardiness,
                "edd_tardy_jobs": float(edd_metrics.tardy_jobs),
                "optimized_tardy_jobs": float(optimized_metrics.tardy_jobs),
                "edd_makespan": edd_metrics.makespan,
                "optimized_makespan": optimized_metrics.makespan,
            }
        )
    sensitivity_frame = pd.DataFrame(sensitivity_rows)
    sensitivity_frame.to_csv(output_dir / "sensitivity_analysis.csv", index=False)

    exact_benchmark, exact_solver_name, exact_search_count = _exact_micro_benchmark(seed, weights=resolved_weights)
    exact_benchmark.to_csv(output_dir / "exact_micro_benchmark.csv", index=False)

    if public_benchmark_enabled:
        benchmark_dir = Path(__file__).resolve().parent / "benchmark_data" / "brandimarte"
        public_benchmark = run_public_benchmark_suite(
            benchmark_dir,
            benchmark_dir / "instances.json",
            seed=tuple(seed + 50_000 + offset for offset in range(3)),
            heuristic_iterations=public_iterations,
            heuristic_restarts=public_restarts,
        )
    else:
        public_benchmark = pd.DataFrame(
            columns=[
                "instance", "seed", "layout", "makespan", "known_makespan",
                "reference_type", "gap_vs_known_pct", "objective", "valid",
            ]
        )
    public_benchmark.to_csv(output_dir / "public_benchmark.csv", index=False)

    ablation_frame = run_ablation_experiment(
        scenario,
        seed=seed + 20_000,
        iterations=ablation_iterations,
        restarts=robustness_restarts,
        weights=resolved_weights,
    )
    ablation_frame.to_csv(output_dir / "ablation_results.csv", index=False)

    scale_source = build_scenario(
        seed=seed + 300,
        job_count=20,
        horizon=scenario.horizon,
        due_date_start=source_due_date,
    )
    scale_seeds = tuple(seed + 30_000 + offset for offset in range(scale_seed_count))
    scale_frame = run_scale_experiment(
        scale_source,
        job_counts=(8, 12, 16, 20),
        seeds=scale_seeds,
        iterations=scale_iterations,
        restarts=robustness_restarts,
        weights=resolved_weights,
    )
    scale_frame.to_csv(output_dir / "scale_benchmark.csv", index=False)

    weight_frame = run_weight_sensitivity(
        scenario,
        seed=seed + 40_000,
        iterations=weight_iterations,
        restarts=robustness_restarts,
    )
    weight_frame.to_csv(output_dir / "weight_sensitivity.csv", index=False)

    _plot_gantt(output_dir, scenario, baselines["EDD"], "gantt_edd.png")
    _plot_gantt(output_dir, scenario, optimized, "gantt_optimized.png")
    _plot_metrics(output_dir, metrics_frame)
    _plot_machine_loads(output_dir, pd.DataFrame(machine_load_records(scenario, [baselines["EDD"], optimized])))
    _plot_due_dates(output_dir, scenario, optimized)
    _plot_trace(output_dir, optimized.trace)
    _plot_sensitivity(output_dir, sensitivity_frame)
    _plot_ablation(output_dir, ablation_frame)
    _plot_scale(output_dir, scale_frame)
    _write_report(
        output_dir,
        scenario,
        metrics_frame,
        validation,
        sensitivity_frame,
        robustness_summary,
        exact_benchmark,
        robustness_seed_count,
        ablation_frame,
        scale_frame,
        weight_frame,
        public_benchmark,
        exact_solver_name,
        resolved_weights,
        config or {},
    )
    metadata = {
        "seed": seed,
        "trace_points": len(optimized.trace),
        "job_count": len(scenario.jobs),
        "robustness_seed_count": robustness_seed_count,
        "robustness_iterations": robustness_iterations,
        "robustness_restarts": robustness_restarts,
        "sensitivity_iterations": sensitivity_iterations,
        "ablation_iterations": ablation_iterations,
        "scale_iterations": scale_iterations,
        "scale_seed_count": scale_seed_count,
        "weight_iterations": weight_iterations,
        "public_iterations": public_iterations,
        "public_restarts": public_restarts,
        "local_search_rounds": local_search_rounds,
        "use_gaps": use_gaps,
        "enforce_horizon": enforce_horizon,
        "exact_solver": exact_solver_name,
        "exact_search_states": exact_search_count,
        "public_benchmark": "Brandimarte-MK01-MK10",
        "public_benchmark_enabled": public_benchmark_enabled,
        "objective_weights": resolved_weights,
        "config": config or {},
    }
    (output_dir / "run_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    optimized_row = metrics_frame.loc[metrics_frame["layout"] == "Hybrid-SA"].iloc[0]
    robust_objective_mean = float(robustness_summary.loc[robustness_summary["metric"] == "objective", "optimized_mean"].iloc[0])
    return {
        "headline": {
            "jobs": str(len(scenario.jobs)),
            "machines": str(len(scenario.machines)),
            "edd_total_tardiness": f"{metrics_frame.loc[metrics_frame['layout'] == 'EDD', 'total_tardiness'].iloc[0]:.2f}",
            "optimized_total_tardiness": f"{optimized_row['total_tardiness']:.2f}",
            "optimized_makespan": f"{optimized_row['makespan']:.2f}",
            "optimized_bottleneck": str(optimized_row["bottleneck_machine"]),
            "robust_objective_mean": f"{robust_objective_mean:.2f}",
        },
        "metrics": metrics_frame,
        "validation": validation,
    }
