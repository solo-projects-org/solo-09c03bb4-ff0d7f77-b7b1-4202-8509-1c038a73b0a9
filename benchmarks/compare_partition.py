#!/usr/bin/env python3
"""同一批 40 笔数据，对比分厅组优化前后的 DP 状态数与峰值内存。

旧实现冻结在 ``benchmarks/baseline_solver.py``（本特性修改前的 ``app/solver.py``）。
脚本只使用标准库，可直接运行：

    python3 benchmarks/compare_partition.py

内存数据由两个独立子进程分别采集，避免前一个实现的分配污染后一个实现的峰值。
"""

from __future__ import annotations

import importlib.util
import json
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = ROOT / "benchmarks" / "baseline_solver.py"

HALLS = ("A", "B", "C")
RECORD_COUNT = 40
FINAL_COUNT_PER_HALL = 6


def build_payload() -> dict:
    """构造三个互不相连、只与 OUT 往来的厅。

    40 笔按 A/B/C 轮转，全部为 OUT -> 厅；末尾要求每厅 6 人。前向 DP 在最后
    一个边界前仍会枚举各厅保留笔数的笛卡尔积，因此足以暴露联合枚举开销。
    """
    records = []
    for i in range(RECORD_COUNT):
        hall = HALLS[i % len(HALLS)]
        records.append(
            {
                "id": i + 1,
                "door": f"D{hall}",
                "from": "OUT",
                "to": hall,
            }
        )
    return {
        "halls": list(HALLS),
        "initial": {h: 0 for h in HALLS},
        "doors": [
            {"name": f"D{h}", "connects": ["OUT", h]} for h in HALLS
        ],
        "records": records,
        "headcounts": [
            {
                "after_record": RECORD_COUNT,
                "hall": h,
                "count": FINAL_COUNT_PER_HALL,
            }
            for h in HALLS
        ],
    }


def load_baseline():
    spec = importlib.util.spec_from_file_location(
        "frozen_baseline_solver", BASELINE_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载基线求解器：{BASELINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    # dataclasses 在 Python 3.11 处理 KW_ONLY 时会按模块名回查 sys.modules。
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def baseline_state_counts(payload: dict) -> tuple[dict, dict]:
    baseline = load_baseline()
    captured: dict = {}

    def profile(frame, event: str, _arg):
        if (
            event == "return"
            and frame.f_code.co_name == "solve"
            and Path(frame.f_code.co_filename).resolve() == BASELINE_PATH.resolve()
        ):
            loc = frame.f_locals
            f_layers = loc["F"]
            b_layers = loc["B"]
            captured["forward_state_layers"] = sum(len(x) for x in f_layers)
            captured["backward_state_layers"] = sum(len(x) for x in b_layers)
            captured["max_forward_layer_states"] = max(
                (len(x) for x in f_layers), default=0
            )
            captured["max_backward_layer_states"] = max(
                (len(x) for x in b_layers), default=0
            )
        return profile

    sys.setprofile(profile)
    try:
        result = baseline.solve(payload)
    finally:
        sys.setprofile(None)
    return result, captured


def optimized_state_counts(payload: dict) -> tuple[dict, dict]:
    sys.path.insert(0, str(ROOT))
    from app.solver import solve_with_stats

    result, stats = solve_with_stats(payload)
    counts = {
        "forward_state_layers": stats["forward_state_layers"],
        "backward_state_layers": sum(
            g["backward_state_layers"] for g in stats["groups"]
        ),
        "max_forward_layer_states": stats["max_forward_layer_states"],
        "max_backward_layer_states": max(
            (g["max_backward_layer_states"] for g in stats["groups"]),
            default=0,
        ),
        "group_count": stats["group_count"],
    }
    return result, counts


def memory_child(mode: str, payload_path: str) -> None:
    import tracemalloc

    payload = json.loads(Path(payload_path).read_text(encoding="utf-8"))
    if mode == "baseline":
        solver = load_baseline()
        solve = solver.solve
    elif mode == "optimized":
        sys.path.insert(0, str(ROOT))
        from app.solver import solve

    tracemalloc.start()
    result = solve(payload)
    _current, python_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    rss_peak_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        json.dumps(
            {
                "feasible": result["feasible"],
                "min_removed": result.get("min_removed"),
                "tracemalloc_peak_bytes": python_peak,
                "rss_peak_kb": rss_peak_kb,
            },
            ensure_ascii=False,
        )
    )


def run_memory_child(mode: str, payload_path: Path) -> dict:
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).resolve()),
            "--child",
            mode,
            str(payload_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


def ratio(old: float, new: float) -> str:
    if new <= 0:
        return "n/a"
    return f"{old / new:.1f}x"


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "--child":
        memory_child(sys.argv[2], sys.argv[3])
        return

    payload = build_payload()
    old_result, old_states = baseline_state_counts(payload)
    new_result, new_states = optimized_state_counts(payload)

    assert old_result["feasible"] == new_result["feasible"] is True
    assert old_result["min_removed"] == new_result["min_removed"]

    with tempfile.TemporaryDirectory(prefix="access-partition-bench-") as tmp:
        payload_path = Path(tmp) / "same-payload.json"
        payload_path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
        old_mem = run_memory_child("baseline", payload_path)
        new_mem = run_memory_child("optimized", payload_path)

    old_total_states = (
        old_states["forward_state_layers"]
        + old_states["backward_state_layers"]
    )
    new_total_states = (
        new_states["forward_state_layers"]
        + new_states["backward_state_layers"]
    )

    print("# 分厅组优化前后对比")
    print()
    print(
        f"- 同一批数据：{RECORD_COUNT} 笔 OUT→厅记录，"
        f"{len(HALLS)} 个互不相连的厅，末尾各要求 {FINAL_COUNT_PER_HALL} 人"
    )
    print(
        f"- 两边结果一致：feasible={new_result['feasible']}, "
        f"max_kept={new_result['max_kept']}, "
        f"min_removed={new_result['min_removed']}"
    )
    print()
    print("| 指标 | 优化前联合 DP | 优化后分厅组 DP | 下降倍数 |")
    print("| --- | ---: | ---: | ---: |")
    print(
        "| F+B 状态层条目总数 | "
        f"{old_total_states} | {new_total_states} | "
        f"{ratio(old_total_states, new_total_states)} |"
    )
    print(
        "| 最大前向单层状态数 | "
        f"{old_states['max_forward_layer_states']} | "
        f"{new_states['max_forward_layer_states']} | "
        f"{ratio(old_states['max_forward_layer_states'], new_states['max_forward_layer_states'])} |"
    )
    print(
        "| 最大后向单层状态数 | "
        f"{old_states['max_backward_layer_states']} | "
        f"{new_states['max_backward_layer_states']} | "
        f"{ratio(old_states['max_backward_layer_states'], new_states['max_backward_layer_states'])} |"
    )
    print(
        "| tracemalloc 峰值分配 | "
        f"{old_mem['tracemalloc_peak_bytes'] / 1024:.1f} KiB | "
        f"{new_mem['tracemalloc_peak_bytes'] / 1024:.1f} KiB | "
        f"{ratio(old_mem['tracemalloc_peak_bytes'], new_mem['tracemalloc_peak_bytes'])} |"
    )
    print(
        "| 进程 RSS 峰值 | "
        f"{old_mem['rss_peak_kb'] / 1024:.1f} MiB | "
        f"{new_mem['rss_peak_kb'] / 1024:.1f} MiB | "
        f"{ratio(old_mem['rss_peak_kb'], new_mem['rss_peak_kb'])} |"
    )
    print()
    print(
        "注：状态层条目为各 DP 层 `len(F[i])/len(B[i])` 之和；"
        "RSS 含解释器基础占用，因此倍数通常小于 tracemalloc 与状态数倍数。"
    )


if __name__ == "__main__":
    main()
