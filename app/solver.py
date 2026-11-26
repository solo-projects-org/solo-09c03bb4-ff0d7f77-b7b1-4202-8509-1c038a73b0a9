"""门禁流水最小剔除求解器。

问题建模
========
- 最多 3 个展厅（厅内人数必须始终 >= 0），外加一个不受人数约束的室外 ``OUT``。
- 每扇门连接两个位置；一笔刷卡记录给出 ``door`` 与 ``from``/``to``（须与门的
  两端一致）。保留该记录时，出发点人数 -1、到达点人数 +1（OUT 不记账）。
- 人工点数是边界约束：在第 ``after_record`` 笔刷卡的决定全部做完之后，某厅人数
  必须恰好等于清点值。
- 要找保留记录数最多（剔除最少）的子序列；并区分：
  * 所有最优方案都剔除的记录（必剔）；
  * 仅部分最优方案剔除的记录（可选剔除）；
  * 所有最优方案都保留的记录（必留，辅助输出）。

按实际刷卡分厅组
================
只有本批真实刷卡中同时触及两个展厅的记录，才会把这两个厅并入同一厅组；只与
OUT 往来的厅不会通过 OUT 与其它厅相连。互不相连的厅组分别做低维 DP，最后再把
各组的最优决策按原流水位置合并。

分组 DP 仍遍历完整的全局刷卡边界：属于其它厅组的记录在本组中是“状态不变”的
空步骤。因此，某厅在另一组的一笔刷卡之后接受清点时，仍在原来的 ``after_record``
边界被检查，不会因为压缩了本组记录而错位。

算法
====
每个厅组内按全局刷卡次序分层做 0/1 DP，状态是该组各厅当前人数。

* 前向 ``F[i][state]``：处理完前 i 笔（i 取 0..n）后处于 state 时，最多保留几笔。
* 后向 ``B[i][state]``：处理完前 i 笔后处于 state 时，到末尾最多还能保留几笔
  （含全部点数约束）。
* 对第 i+1 笔组内记录分别判断它能否被某个最优方案**保留**或**剔除**。

人数有界：每笔最多让一个厅 +/-1，因此任何状态相对初值的偏移都在 [-n, n]，
状态空间完全可控（n <= 40，厅数 <= 3）。分组后，多个只与 OUT 往来的厅不再
产生笛卡尔积状态。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

OUT = "OUT"

CATEGORY_ALWAYS_REMOVED = "always_removed"
CATEGORY_OPTIONAL_REMOVED = "optional_removed"
CATEGORY_ALWAYS_KEPT = "always_kept"


class ProblemError(ValueError):
    """输入数据本身不合法（与“无解”不同：无解指约束互相冲突）。"""


@dataclass(frozen=True)
class SolveInput:
    halls: list[str]
    initial: dict[str, int]
    doors: dict[str, tuple[str, str]]
    directions: list[tuple[str, str]]  # 每笔刷卡的 (from, to)
    deltas: list[tuple[int, ...]]      # 每笔刷卡对各厅人数的增量
    headcounts: list[dict]             # [{after_record, hall, count}]
    record_ids: list                   # 原始记录号（用于回显）


def build_input(payload: dict) -> SolveInput:
    halls = payload["halls"]
    if not 1 <= len(halls) <= 3:
        raise ProblemError("展厅数量须在 1~3 之间")
    if len(set(halls)) != len(halls):
        raise ProblemError("展厅名称不可重复")
    if OUT in halls:
        raise ProblemError(f"{OUT} 为保留名称，不能用作展厅名")

    initial = payload.get("initial", {})
    unknown_init = set(initial) - set(halls)
    if unknown_init:
        raise ProblemError(f"initial 包含未知展厅：{sorted(unknown_init)}")
    init_vec = []
    for h in halls:
        v = initial.get(h, 0)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ProblemError(f"展厅 {h} 的起始人数须为非负整数")
        init_vec.append(v)

    doors: dict[str, tuple[str, str]] = {}
    for d in payload.get("doors", []):
        name = d["name"]
        if name in doors:
            raise ProblemError(f"门名称重复：{name}")
        a, b = d["connects"][0], d["connects"][1]
        for loc in (a, b):
            if loc != OUT and loc not in halls:
                raise ProblemError(f"门 {name} 连接了未知位置 {loc}")
        if a == b:
            raise ProblemError(f"门 {name} 的两端不能相同")
        doors[name] = (a, b)

    records = payload.get("records", [])
    if len(records) > 40:
        raise ProblemError("刷卡记录最多 40 笔")

    directions: list[tuple[str, str]] = []
    deltas: list[tuple[int, ...]] = []
    record_ids: list = []
    for idx, r in enumerate(records, start=1):
        rid = r.get("id")
        if rid is None:
            rid = idx
        if rid in record_ids:
            raise ProblemError(f"刷卡记录号重复：{rid}")
        record_ids.append(rid)
        door = r["door"]
        if door not in doors:
            raise ProblemError(f"记录 {rid} 引用了未知的门 {door}")
        frm, to = r["from"], r["to"]
        ends = doors[door]
        if (frm, to) != ends and (to, frm) != ends:
            raise ProblemError(f"记录 {rid} 的方向与门 {door} 的两端不符")
        directions.append((frm, to))
        delta = [0] * len(halls)
        if frm != OUT:
            delta[halls.index(frm)] -= 1
        if to != OUT:
            delta[halls.index(to)] += 1
        deltas.append(tuple(delta))

    headcounts = payload.get("headcounts", [])
    seen = set()
    for hc in headcounts:
        ar, hall, cnt = hc["after_record"], hc["hall"], hc["count"]
        if not 0 <= ar <= len(records):
            raise ProblemError("after_record 超出刷卡记录范围")
        if hall not in halls:
            raise ProblemError(f"点数针对未知展厅 {hall}")
        if not isinstance(cnt, int) or isinstance(cnt, bool) or cnt < 0:
            raise ProblemError("人工点数值须为非负整数")
        key = (ar, hall)
        if key in seen:
            raise ProblemError(f"同一厅在同一边界（第 {ar} 笔后）只能有一次点数")
        seen.add(key)

    return SolveInput(
        halls=halls,
        initial={h: init_vec[i] for i, h in enumerate(halls)},
        doors=doors,
        directions=directions,
        deltas=deltas,
        headcounts=headcounts,
        record_ids=record_ids,
    )


def _boundary_spec(
    headcounts: list[dict], n: int
) -> list[dict[int, int]]:
    """boundary[i] = 第 i 笔决定做完之后（i 取 0..n）各厅要求的人数。"""
    boundary: list[dict[int, int]] = [dict() for _ in range(n + 1)]
    for hc in headcounts:
        boundary[hc["after_record"]][hc["hall_index"]] = hc["count"]
    return boundary


def _passes(state: tuple[int, ...], required: dict[int, int]) -> bool:
    return all(state[hi] == cnt for hi, cnt in required.items())


def _add_delta(state: tuple[int, ...], delta: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(s + d for s, d in zip(state, delta))


def solve(payload: dict) -> dict:
    """保持原有 ``/solve`` 返回结构的入口。"""
    response, _stats = solve_with_stats(payload)
    return response


def solve_with_stats(payload: dict) -> tuple[dict, dict]:
    """求解并额外返回分组/DP 层数统计，供性能对比与测试使用。"""
    data = build_input(payload)
    n = len(data.deltas)
    hall_index = {h: i for i, h in enumerate(data.halls)}
    indexed_hc = [
        {
            "after_record": hc["after_record"],
            "hall": hc["hall"],
            "hall_index": hall_index[hc["hall"]],
            "count": hc["count"],
        }
        for hc in data.headcounts
    ]
    start = tuple(data.initial[h] for h in data.halls)

    group_indices, hall_group, record_group = _partition_by_actual_swipes(
        data, hall_index
    )

    labels_by_position: list[Optional[str]] = [None] * n
    kept_by_position = [False] * n
    group_stats: list[dict] = []
    group_best: list[Optional[int]] = []
    failed_boundaries: list[int] = []

    for gid, halls_in_group in enumerate(group_indices):
        group_hcs = []
        local_index = {
            global_hi: local_hi
            for local_hi, global_hi in enumerate(halls_in_group)
        }
        for hc in indexed_hc:
            global_hi = hc["hall_index"]
            if hall_group[global_hi] == gid:
                group_hcs.append({**hc, "hall_index": local_index[global_hi]})

        boundary = _boundary_spec(group_hcs, n)
        group_start = tuple(start[hi] for hi in halls_in_group)
        active = [record_group[i] == gid for i in range(n)]
        deltas = [
            tuple(data.deltas[i][hi] for hi in halls_in_group)
            if active[i]
            else tuple(0 for _ in halls_in_group)
            for i in range(n)
        ]

        result = _solve_group(n, group_start, deltas, active, boundary)
        group_stats.append(
            {
                "halls": [data.halls[hi] for hi in halls_in_group],
                "active_records": sum(active),
                **result["stats"],
            }
        )

        if result["failed_boundary"] is not None:
            failed_boundaries.append(result["failed_boundary"])
            group_best.append(None)
            continue

        group_best.append(result["best"])
        for i in range(n):
            if active[i]:
                labels_by_position[i] = result["labels"][i]
                kept_by_position[i] = result["kept"][i]

    stats = {
        "hall_count": len(data.halls),
        "group_count": len(group_indices),
        "groups": group_stats,
        "forward_state_layers": sum(
            g["forward_state_layers"] for g in group_stats
        ),
        "backward_state_layers": sum(
            g["backward_state_layers"] for g in group_stats
        ),
        "max_forward_layer_states": max(
            (g["max_forward_layer_states"] for g in group_stats), default=0
        ),
    }

    if failed_boundaries:
        boundary_idx = min(failed_boundaries)
        return _failure_response(indexed_hc, n, boundary_idx), stats

    best = sum(v for v in group_best if v is not None)
    always_removed, optional_removed, always_kept = [], [], []
    chosen_kept, chosen_removed = [], []

    for i in range(n):
        rid = data.record_ids[i]
        category = labels_by_position[i]
        if category == CATEGORY_ALWAYS_REMOVED:
            always_removed.append(rid)
        elif category == CATEGORY_OPTIONAL_REMOVED:
            optional_removed.append(rid)
        elif category == CATEGORY_ALWAYS_KEPT:
            always_kept.append(rid)
        else:  # pragma: no cover - 每条记录都必须属于一个厅组
            raise RuntimeError(f"记录 {rid} 未得到分类")

        if kept_by_position[i]:
            chosen_kept.append(rid)
        else:
            chosen_removed.append(rid)

    assert len(chosen_kept) == best
    assert len(chosen_removed) == n - best
    _verify_plan(data, start, chosen_kept, _boundary_spec(indexed_hc, n))

    response = {
        "feasible": True,
        "total_records": n,
        "max_kept": best,
        "min_removed": n - best,
        "always_removed": always_removed,
        "optional_removed": optional_removed,
        "always_kept": always_kept,
        "example_optimal_plan": {
            "kept": chosen_kept,
            "removed": chosen_removed,
        },
    }
    return response, stats


def _partition_by_actual_swipes(
    data: SolveInput, hall_index: dict[str, int]
) -> tuple[tuple[tuple[int, ...], ...], list[int], list[int]]:
    """按本批真实刷卡构造并查集厅组。

    只有一笔刷卡的 from/to 都是展厅时才 union 两厅；OUT 不参与 union，因此
    不会把两个只分别与 OUT 往来的厅连起来。
    """
    hall_count = len(data.halls)
    parent = list(range(hall_count))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for frm, to in data.directions:
        if frm != OUT and to != OUT:
            union(hall_index[frm], hall_index[to])

    grouped: dict[int, list[int]] = {}
    for hi in range(hall_count):
        grouped.setdefault(find(hi), []).append(hi)
    group_indices = tuple(
        tuple(his) for his in sorted(grouped.values(), key=lambda his: his[0])
    )

    hall_group = [-1] * hall_count
    for gid, his in enumerate(group_indices):
        for hi in his:
            hall_group[hi] = gid

    record_group: list[int] = []
    for frm, to in data.directions:
        if frm != OUT:
            gid = hall_group[hall_index[frm]]
            if to != OUT:
                # 真实跨厅刷卡已经 union；此断言同时防止未来分区逻辑误改。
                assert gid == hall_group[hall_index[to]]
        elif to != OUT:
            gid = hall_group[hall_index[to]]
        else:  # pragma: no cover - 校验阶段已禁止 OUT-OUT 同门
            raise ProblemError("存在 OUT 到 OUT 的无效刷卡")
        record_group.append(gid)

    return group_indices, hall_group, record_group


def _solve_group(
    n: int,
    start: tuple[int, ...],
    deltas: list[tuple[int, ...]],
    active: list[bool],
    boundary: list[dict[int, int]],
) -> dict:
    """对一个互不相连的厅组执行前后向 DP。

    ``active[i] is False`` 表示第 i 笔全局刷卡属于其它厅组：本组人数不变，
    但仍会施加 ``boundary[i+1]``，以保留原流水位置上的清点约束。
    """
    # ---------- 前向 DP ----------
    F: list[dict[tuple[int, ...], int]] = [dict() for _ in range(n + 1)]
    if _passes(start, boundary[0]):
        F[0][start] = 0
    else:
        return _group_failure(0, F, [dict() for _ in range(n + 1)])

    earliest_failed: Optional[int] = None
    for i in range(n):
        if not active[i]:
            # 其它厅组的刷卡不改变本组状态；无边界裁剪时直接复用映射，避免
            # 复制一份完全相同的状态层。
            nxt = F[i]
            required = boundary[i + 1]
            if required:
                nxt = {s: k for s, k in nxt.items() if _passes(s, required)}
            F[i + 1] = nxt
            if required and not nxt:
                earliest_failed = i + 1
                break
            continue

        delta = deltas[i]
        nxt_active: dict[tuple[int, ...], int] = {}
        for state, kept in F[i].items():
            # 剔除本笔：状态不变
            cand = nxt_active.get(state)
            if cand is None or kept > cand:
                nxt_active[state] = kept
            # 保留本笔：出发点厅不能变负（所有 -1 都落在源厅）
            new_state = _add_delta(state, delta)
            if all(v >= 0 for v in new_state):
                cand = nxt_active.get(new_state)
                if cand is None or kept + 1 > cand:
                    nxt_active[new_state] = kept + 1

        required = boundary[i + 1]
        if required:
            nxt_active = {
                s: k for s, k in nxt_active.items() if _passes(s, required)
            }
        F[i + 1] = nxt_active
        if required and not nxt_active:
            earliest_failed = i + 1
            break

    empty_forward = earliest_failed is not None or not F[n]
    if empty_forward:
        if earliest_failed is None:  # 防御：正常空层只会由边界裁剪产生
            earliest_failed = next(
                (i for i in range(n + 1) if not F[i]), n
            )
        return _group_failure(earliest_failed, F, None)

    best = max(F[n].values())

    # ---------- 后向 DP ----------
    B: list[dict[tuple[int, ...], int]] = [dict() for _ in range(n + 1)]
    for state in F[n]:
        B[n][state] = 0

    for i in range(n - 1, -1, -1):
        if not active[i]:
            # 状态不变。B[i+1] 的键来自 F[i+1]，已经通过 boundary[i+1]；
            # 若该边界有点数，前向 F[i+1] 已完成裁剪。
            B[i] = B[i + 1]
            continue

        delta = deltas[i]
        required = boundary[i + 1]
        bi: dict[tuple[int, ...], int] = {}
        for state in F[i]:
            best_suffix: Optional[int] = None
            # 剔除第 i+1 笔
            if _passes(state, required) and state in B[i + 1]:
                best_suffix = B[i + 1][state]
            # 保留第 i+1 笔
            new_state = _add_delta(state, delta)
            if all(v >= 0 for v in new_state) and _passes(new_state, required):
                cand = B[i + 1].get(new_state)
                if cand is not None:
                    value = cand + 1
                    if best_suffix is None or value > best_suffix:
                        best_suffix = value
            if best_suffix is not None:
                bi[state] = best_suffix
        B[i] = bi

    # ---------- 逐笔分类 ----------
    labels: list[Optional[str]] = [None] * n
    for i in range(n):
        if not active[i]:
            continue

        delta = deltas[i]
        required = boundary[i + 1]
        retainable = False
        removable = False
        for state, kept in F[i].items():
            new_state = _add_delta(state, delta)
            if (
                all(v >= 0 for v in new_state)
                and _passes(new_state, required)
                and B[i + 1].get(new_state) is not None
                and kept + 1 + B[i + 1][new_state] == best
            ):
                retainable = True

            if (
                _passes(state, required)
                and B[i + 1].get(state) is not None
                and kept + B[i + 1][state] == best
            ):
                removable = True

            if retainable and removable:
                break

        if not retainable:
            labels[i] = CATEGORY_ALWAYS_REMOVED
        elif removable:
            labels[i] = CATEGORY_OPTIONAL_REMOVED
        else:
            labels[i] = CATEGORY_ALWAYS_KEPT

    # ---------- 构造组内示例最优方案（贪心：能留就留）----------
    kept_flags = [False] * n
    state = start
    for i in range(n):
        required = boundary[i + 1]
        if not active[i]:
            # 其它组记录不改变状态；可行 DP 保证该状态通过此处清点。
            assert _passes(state, required)
            assert state in F[i + 1]
            continue

        delta = deltas[i]
        new_state = _add_delta(state, delta)
        kept_to_here = F[i].get(state)
        if (
            kept_to_here is not None
            and all(v >= 0 for v in new_state)
            and _passes(new_state, required)
            and B[i + 1].get(new_state) is not None
            and kept_to_here + 1 + B[i + 1][new_state] == best
        ):
            kept_flags[i] = True
            state = new_state
        else:
            kept_flags[i] = False
            # 剔除后状态不变；它必能通过边界，否则该 state 不会出现在 F[i+1]。
            assert _passes(state, required)
            assert B[i + 1].get(state) is not None

    stats = {
        "forward_state_layers": sum(len(layer) for layer in F),
        "backward_state_layers": sum(len(layer) for layer in B),
        "max_forward_layer_states": max(len(layer) for layer in F),
        "max_backward_layer_states": max(len(layer) for layer in B),
    }
    return {
        "failed_boundary": None,
        "best": best,
        "labels": labels,
        "kept": kept_flags,
        "stats": stats,
    }


def _group_failure(
    boundary_idx: int,
    F: list[dict[tuple[int, ...], int]],
    B: Optional[list[dict[tuple[int, ...], int]]],
) -> dict:
    """构造厅组失败结果；失败时不运行后向 DP。"""
    return {
        "failed_boundary": boundary_idx,
        "best": None,
        "labels": [],
        "kept": [],
        "stats": {
            "forward_state_layers": sum(len(layer) for layer in F),
            "backward_state_layers": sum(len(layer) for layer in (B or [])),
            "max_forward_layer_states": max(
                (len(layer) for layer in F), default=0
            ),
            "max_backward_layer_states": 0,
        },
    }


def _failure_response(
    indexed_hc: list[dict], n: int, boundary_idx: int
) -> dict:
    failed_list = _hcs_at(indexed_hc, boundary_idx)
    if not failed_list:  # pragma: no cover - 防御性回执
        return {
            "feasible": False,
            "total_records": n,
            "failed_headcount": None,
            "failed_headcounts_at_boundary": [],
            "message": "无可行方案",
        }

    first = failed_list[0]
    if boundary_idx == 0:
        detail = ", ".join(f"{x['hall']}={x['count']}" for x in failed_list)
        message = (
            f"第 {first['ordinal']} 次人工点数"
            f"（开门前/第 0 笔刷卡后清点 {detail}）"
            "与起始人数冲突，从该次点数起无法同时对上"
        )
    else:
        detail = ", ".join(
            f"第 {x['ordinal']} 次 {x['hall']}={x['count']}" for x in failed_list
        )
        message = (
            f"第 {first['ordinal']} 次人工点数起无法同时对上"
            f"（第 {first['after_record']} 笔刷卡后的清点：{detail}）"
        )

    return {
        "feasible": False,
        "total_records": n,
        "failed_headcount": first,
        "failed_headcounts_at_boundary": failed_list,
        "message": message,
    }


def _hcs_at(headcounts: list[dict], boundary_idx: int) -> list[dict]:
    """返回该边界上的全部点数（按输入次序），并标注各自是第几次点数。"""
    return [
        {
            "ordinal": ordinal,
            "after_record": hc["after_record"],
            "hall": hc["hall"],
            "count": hc["count"],
        }
        for ordinal, hc in enumerate(headcounts, start=1)
        if hc["after_record"] == boundary_idx
    ]


def _verify_plan(
    data: SolveInput,
    start: tuple[int, ...],
    kept_ids: list,
    boundary: list[dict[int, int]],
) -> None:
    """对构造出的方案做一次独立模拟校验（人数非负 + 点数全对上）。"""
    state = start
    assert _passes(state, boundary[0])
    kept_set = set(kept_ids)
    for i in range(len(data.deltas)):
        if data.record_ids[i] in kept_set:
            state = _add_delta(state, data.deltas[i])
            assert all(v >= 0 for v in state), "方案导致厅内人数为负"
        assert _passes(state, boundary[i + 1]), "方案未通过人工点数"
