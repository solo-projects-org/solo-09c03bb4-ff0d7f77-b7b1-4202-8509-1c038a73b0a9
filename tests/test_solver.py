"""手工设计的对照场景与随机差分测试。"""

from __future__ import annotations

import random

from fastapi.testclient import TestClient

from app.main import app
from app.solver import OUT, solve, solve_with_stats
from tests.brute import brute_force

client = TestClient(app)


# ---------- 场景 1：全部保留即可，点数全对上 ----------
SCENARIO_BASIC = {
    "halls": ["A", "B"],
    "initial": {"A": 2, "B": 1},
    "doors": [
        {"name": "D1", "connects": ["A", "B"]},
        {"name": "D2", "connects": [OUT, "A"]},
    ],
    "records": [
        {"id": "r1", "door": "D1", "from": "A", "to": "B"},
        {"id": "r2", "door": "D2", "from": OUT, "to": "A"},
        {"id": "r3", "door": "D2", "from": "A", "to": OUT},
    ],
    "headcounts": [
        {"after_record": 1, "hall": "A", "count": 1},
        {"after_record": 3, "hall": "A", "count": 1},
        {"after_record": 3, "hall": "B", "count": 2},
    ],
}

# ---------- 场景 2：两笔都把人往外刷，只能留一笔；两个最优方案 ----------
SCENARIO_TIE = {
    "halls": ["A"],
    "initial": {"A": 1},
    "doors": [{"name": "D1", "connects": [OUT, "A"]}],
    "records": [
        {"id": 1, "door": "D1", "from": "A", "to": OUT},
        {"id": 2, "door": "D1", "from": "A", "to": OUT},
    ],
    "headcounts": [{"after_record": 2, "hall": "A", "count": 0}],
}

# ---------- 场景 3：第一笔物理上不可能保留（无源可出），必剔 ----------
SCENARIO_FORCED = {
    "halls": ["A"],
    "initial": {"A": 0},
    "doors": [{"name": "D1", "connects": [OUT, "A"]}],
    "records": [
        {"id": "x1", "door": "D1", "from": "A", "to": OUT},
        {"id": "x2", "door": "D1", "from": OUT, "to": "A"},
        {"id": "x3", "door": "D1", "from": "A", "to": OUT},
    ],
    "headcounts": [{"after_record": 3, "hall": "A", "count": 0}],
}

# ---------- 场景 4：第 1 次点数（第 0 笔后）就不可能对上 ----------
SCENARIO_FAIL_EARLY = {
    "halls": ["A"],
    "initial": {"A": 3},
    "doors": [{"name": "D1", "connects": [OUT, "A"]}],
    "records": [{"door": "D1", "from": OUT, "to": "A"}],
    "headcounts": [
        {"after_record": 0, "hall": "A", "count": 5},
        {"after_record": 1, "hall": "A", "count": 4},
    ],
}

# ---------- 场景 5：第 2 次点数起无法对上（前 1 次可以） ----------
SCENARIO_FAIL_LATER = {
    "halls": ["A"],
    "initial": {"A": 1},
    "doors": [{"name": "D1", "connects": [OUT, "A"]}],
    "records": [
        {"door": "D1", "from": "A", "to": OUT},      # 1: A 1->0
        {"door": "D1", "from": "A", "to": OUT},      # 2: 会变负
        {"door": "D1", "from": OUT, "to": "A"},      # 3
    ],
    "headcounts": [
        {"after_record": 1, "hall": "A", "count": 0},   # 第 1 次，可满足
        {"after_record": 3, "hall": "A", "count": 99},  # 第 2 次，绝无可能
    ],
}

# ---------- 场景 6：两个最优方案，r2 必留 ----------
SCENARIO_MIXED = {
    "halls": ["A"],
    "initial": {"A": 1},
    "doors": [{"name": "D1", "connects": [OUT, "A"]}],
    "records": [
        {"id": "r1", "door": "D1", "from": "A", "to": OUT},
        {"id": "r2", "door": "D1", "from": OUT, "to": "A"},
        {"id": "r3", "door": "D1", "from": "A", "to": OUT},
    ],
    "headcounts": [{"after_record": 3, "hall": "A", "count": 1}],
}


def test_scenario_basic():
    r = solve(SCENARIO_BASIC)
    assert r["feasible"]
    assert r["min_removed"] == 0
    assert r["max_kept"] == 3
    assert r["always_removed"] == [] and r["optional_removed"] == []
    assert r["always_kept"] == ["r1", "r2", "r3"]
    assert r["example_optimal_plan"]["removed"] == []


def test_scenario_tie():
    r = solve(SCENARIO_TIE)
    assert r["feasible"]
    assert r["min_removed"] == 1
    assert r["always_removed"] == []
    assert sorted(r["optional_removed"]) == [1, 2]
    assert r["always_kept"] == []
    assert len(r["example_optimal_plan"]["removed"]) == 1


def test_scenario_forced():
    # 保留序列必须是 [x2, x3]（先入后出，A 始终非负且终点为 0），
    # 任何其它组合都无法同时满足非负与终点点数，故 x1 必剔、x2/x3 必留。
    r = solve(SCENARIO_FORCED)
    b = brute_force(SCENARIO_FORCED)
    assert r["feasible"]
    assert r["min_removed"] == 1
    assert r["always_removed"] == ["x1"]
    assert r["optional_removed"] == []
    assert sorted(r["always_kept"]) == ["x2", "x3"]
    _assert_matches_brute(r, b)


def test_scenario_fail_early():
    r = solve(SCENARIO_FAIL_EARLY)
    assert not r["feasible"]
    # 第 0 笔后的初始清点是全部点数中的第 1 次，且与起始人数 3 直接冲突
    assert r["failed_headcount"]["ordinal"] == 1
    assert r["failed_headcount"]["after_record"] == 0


def test_fail_later_reports_ordinal_not_overwritten_by_earlier_boundary():
    # 回归：边界 0 已空时不能被后续空层覆盖“最早失败点数”
    r = solve(SCENARIO_FAIL_EARLY)
    assert r["failed_headcount"]["count"] == 5


def test_scenario_fail_later():
    r = solve(SCENARIO_FAIL_LATER)
    assert not r["feasible"]
    assert r["failed_headcount"]["ordinal"] == 2
    assert r["failed_headcount"]["after_record"] == 3
    assert r["failed_headcount"]["hall"] == "A"


def test_scenario_mixed():
    r = solve(SCENARIO_MIXED)
    b = brute_force(SCENARIO_MIXED)
    assert r["feasible"]
    # 两个最优方案：剔 r1（留 r2,r3）或剔 r3（留 r1,r2），r2 在两个方案中都保留
    assert r["min_removed"] == 1
    assert r["always_removed"] == []
    assert sorted(r["optional_removed"]) == ["r1", "r3"]
    assert r["always_kept"] == ["r2"]
    _assert_matches_brute(r, b)


def test_api_endpoint_ok():
    resp = client.post("/solve", json=SCENARIO_TIE)
    assert resp.status_code == 200
    body = resp.json()
    assert body["feasible"] and body["min_removed"] == 1
    assert sorted(body["optional_removed"]) == [1, 2]
    # 给出的示例方案确实是最优方案
    assert len(body["example_optimal_plan"]["kept"]) == body["max_kept"]


def test_api_endpoint_infeasible():
    resp = client.post("/solve", json=SCENARIO_FAIL_LATER)
    assert resp.status_code == 200
    body = resp.json()
    assert body["feasible"] is False
    assert body["failed_headcount"]["ordinal"] == 2


def test_api_validation_errors():
    bad = {**SCENARIO_BASIC, "halls": ["A", "A"]}
    assert client.post("/solve", json=bad).status_code == 422

    bad_door = {
        "halls": ["A"],
        "initial": {"A": 0},
        "doors": [{"name": "D1", "connects": [OUT, "A"]}],
        "records": [{"door": "D1", "from": "A", "to": "ZZ"}],
        "headcounts": [],
    }
    assert client.post("/solve", json=bad_door).status_code == 422


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


# ---------- 随机差分测试：DP 结果与暴力枚举逐字段一致 ----------
def _random_payload(rng: random.Random) -> dict:
    hall_names = ["A", "B", "C"][: rng.randint(1, 3)]
    doors = []
    locs = hall_names + [OUT]
    door_names = ["D1", "D2", "D3"]
    for name in door_names[: rng.randint(1, 3)]:
        a, b = rng.sample(locs, 2)
        doors.append({"name": name, "connects": [a, b]})
    n = rng.randint(0, 9)
    records = []
    for i in range(1, n + 1):
        d = rng.choice(doors)
        a, b = d["connects"]
        if rng.random() < 0.5:
            frm, to = a, b
        else:
            frm, to = b, a
        records.append({"id": f"e{i}", "door": d["name"], "from": frm, "to": to})
    headcounts = []
    seen_hc = set()
    for _ in range(rng.randint(0, 2)):
        ar = rng.randint(0, n)
        hall = rng.choice(hall_names)
        if (ar, hall) in seen_hc:
            continue
        seen_hc.add((ar, hall))
        headcounts.append(
            {"after_record": ar, "hall": hall, "count": rng.randint(0, 4)}
        )
    return {
        "halls": hall_names,
        "initial": {h: rng.randint(0, 3) for h in hall_names},
        "doors": doors,
        "records": records,
        "headcounts": headcounts,
    }


def _assert_matches_brute(got: dict, expected: dict) -> None:
    assert got["feasible"] == expected["feasible"]
    if not expected["feasible"]:
        return
    assert got["max_kept"] == expected["max_kept"]
    assert got["min_removed"] == expected["min_removed"]
    assert sorted(got["always_removed"], key=str) == sorted(
        expected["always_removed"], key=str
    )
    assert sorted(got["optional_removed"], key=str) == sorted(
        expected["optional_removed"], key=str
    )
    assert sorted(got["always_kept"], key=str) == sorted(
        expected["always_kept"], key=str
    )
    # 三类划分必须互不相交且覆盖全部记录
    bucket = (
        [str(x) for x in got["always_removed"]]
        + [str(x) for x in got["optional_removed"]]
        + [str(x) for x in got["always_kept"]]
    )
    assert len(bucket) == got["total_records"]
    assert len(set(bucket)) == got["total_records"]


def test_randomized_against_brute_force():
    rng = random.Random(20261126)
    feasible_cases = infeasible_cases = 0
    for _ in range(1500):
        payload = _random_payload(rng)
        got = solve(payload)
        expected = brute_force(payload)
        _assert_matches_brute(got, expected)
        if got["feasible"]:
            feasible_cases += 1
        else:
            infeasible_cases += 1
    # 确认随机样本两类情形都覆盖到了
    assert feasible_cases > 0 and infeasible_cases > 0


def test_max_size_40_runs_fast():
    """40 笔上限下的性能冒烟测试。"""
    rng = random.Random(7)
    payload = _random_payload(rng)
    while len(payload["records"]) < 40:
        d = rng.choice(payload["doors"])
        a, b = d["connects"]
        i = len(payload["records"]) + 1
        frm, to = (a, b) if rng.random() < 0.5 else (b, a)
        payload["records"].append(
            {"id": f"big{i}", "door": d["name"], "from": frm, "to": to}
        )
    import time

    t0 = time.perf_counter()
    r = solve(payload)
    elapsed = time.perf_counter() - t0
    assert r["feasible"] in (True, False)
    assert elapsed < 5.0


# ---------- 边界情形 ----------
def test_empty_records_with_matching_headcount():
    payload = {
        "halls": ["A"],
        "initial": {"A": 2},
        "doors": [],
        "records": [],
        "headcounts": [{"after_record": 0, "hall": "A", "count": 2}],
    }
    r = solve(payload)
    assert r["feasible"] and r["min_removed"] == 0
    assert r["always_kept"] == [] and r["total_records"] == 0


def test_empty_records_conflicting_headcount():
    payload = {
        "halls": ["A"],
        "initial": {"A": 2},
        "doors": [],
        "records": [],
        "headcounts": [{"after_record": 0, "hall": "A", "count": 3}],
    }
    r = solve(payload)
    assert not r["feasible"]
    assert r["failed_headcount"]["ordinal"] == 1


def test_outside_not_counted():
    # OUT 之间不可能有门；这里验证 OUT 侧完全不记账，A 只受本厅出入影响
    payload = {
        "halls": ["A", "B"],
        "initial": {"A": 1, "B": 0},
        "doors": [
            {"name": "D1", "connects": [OUT, "A"]},
            {"name": "D2", "connects": ["A", "B"]},
        ],
        "records": [
            {"id": "a", "door": "D1", "from": "A", "to": OUT},
            {"id": "b", "door": "D1", "from": OUT, "to": "A"},
            {"id": "c", "door": "D2", "from": "A", "to": "B"},
        ],
        "headcounts": [
            {"after_record": 3, "hall": "A", "count": 0},
            {"after_record": 3, "hall": "B", "count": 1},
        ],
    }
    # 全保留模拟：A:1-1+1-1=0，B:0+1=1，全部对上，零剔除
    r = solve(payload)
    assert r["feasible"] and r["min_removed"] == 0
    _assert_matches_brute(r, brute_force(payload))


def test_mixed_string_and_int_record_ids():
    payload = {
        "halls": ["A"],
        "initial": {"A": 0},
        "doors": [{"name": "D1", "connects": [OUT, "A"]}],
        "records": [
            {"id": "evt-7", "door": "D1", "from": "A", "to": OUT},
            {"door": "D1", "from": OUT, "to": "A"},  # 缺省 id -> 2
        ],
        "headcounts": [{"after_record": 2, "hall": "A", "count": 1}],
    }
    # 第 1 笔（evt-7，空厅外出）任何方案都不能留；第 2 笔把 A 变 1，与点数对上
    r = solve(payload)
    assert r["feasible"]
    assert r["always_removed"] == ["evt-7"]
    assert r["always_kept"] == [2]
    _assert_matches_brute(r, brute_force(payload))


def test_no_headcounts_longest_feasible_subsequence():
    # 无点数时，唯一约束是非负；空厅连刷两笔外出，最多留一笔
    payload = {
        "halls": ["A"],
        "initial": {"A": 0},
        "doors": [{"name": "D1", "connects": [OUT, "A"]}],
        "records": [
            {"id": 1, "door": "D1", "from": "A", "to": OUT},
            {"id": 2, "door": "D1", "from": "A", "to": OUT},
            {"id": 3, "door": "D1", "from": OUT, "to": "A"},
        ],
        "headcounts": [],
    }
    r = solve(payload)
    _assert_matches_brute(r, brute_force(payload))
    assert r["feasible"] and r["max_kept"] == 1


def test_two_halls_headcount_same_boundary_both_must_hold():
    payload = {
        "halls": ["A", "B"],
        "initial": {"A": 1, "B": 1},
        "doors": [{"name": "D1", "connects": ["A", "B"]}],
        "records": [{"door": "D1", "from": "A", "to": "B"}],
        "headcounts": [
            {"after_record": 1, "hall": "A", "count": 0},
            {"after_record": 1, "hall": "B", "count": 2},
        ],
    }
    r = solve(payload)
    assert r["feasible"] and r["max_kept"] == 1
    # 把 B 的点数改成对不上的值即无解；同一失败边界上的两条点数都要列出
    payload["headcounts"][1]["count"] = 9
    r2 = solve(payload)
    assert not r2["feasible"]
    assert r2["failed_headcount"]["ordinal"] == 1
    failed_at_boundary = r2["failed_headcounts_at_boundary"]
    assert [x["ordinal"] for x in failed_at_boundary] == [1, 2]
    assert [x["hall"] for x in failed_at_boundary] == ["A", "B"]


# ---------- 按实际刷卡划分厅组 ----------
def test_partition_uses_only_actual_swipes_not_doors_or_out():
    payload = {
        "halls": ["A", "B", "C"],
        "initial": {"A": 0, "B": 0, "C": 0},
        "doors": [
            {"name": "DA", "connects": [OUT, "A"]},
            {"name": "DB", "connects": [OUT, "B"]},
            {"name": "DC", "connects": [OUT, "C"]},
            # 门虽然连接 A/B，但本批没有任何 A<->B 刷卡，不能因此并组。
            {"name": "DAB", "connects": ["A", "B"]},
        ],
        "records": [
            {"id": "a", "door": "DA", "from": OUT, "to": "A"},
            {"id": "b", "door": "DB", "from": OUT, "to": "B"},
            {"id": "c", "door": "DC", "from": OUT, "to": "C"},
        ],
        "headcounts": [],
    }
    result, stats = solve_with_stats(payload)
    assert result["feasible"]
    assert stats["group_count"] == 3
    assert [g["halls"] for g in stats["groups"]] == [["A"], ["B"], ["C"]]
    assert [g["active_records"] for g in stats["groups"]] == [1, 1, 1]


def test_actual_hall_to_hall_swipe_joins_only_those_halls():
    payload = {
        "halls": ["A", "B", "C"],
        "initial": {"A": 1, "B": 0, "C": 0},
        "doors": [
            {"name": "DAB", "connects": ["A", "B"]},
            {"name": "DC", "connects": [OUT, "C"]},
        ],
        "records": [
            {"id": "ab", "door": "DAB", "from": "A", "to": "B"},
            {"id": "c", "door": "DC", "from": OUT, "to": "C"},
        ],
        "headcounts": [],
    }
    result, stats = solve_with_stats(payload)
    assert result["feasible"]
    assert stats["group_count"] == 2
    assert [g["halls"] for g in stats["groups"]] == [["A", "B"], ["C"]]
    assert stats["groups"][0]["active_records"] == 1


def test_independent_groups_are_summed_and_original_order_kept():
    payload = {
        "halls": ["A", "B"],
        "initial": {"A": 1, "B": 1},
        "doors": [
            {"name": "DA", "connects": [OUT, "A"]},
            {"name": "DB", "connects": [OUT, "B"]},
        ],
        "records": [
            {"id": "a1", "door": "DA", "from": "A", "to": OUT},
            {"id": "b1", "door": "DB", "from": "B", "to": OUT},
            {"id": "a2", "door": "DA", "from": "A", "to": OUT},
            {"id": "b2", "door": "DB", "from": "B", "to": OUT},
        ],
        "headcounts": [
            {"after_record": 4, "hall": "A", "count": 0},
            {"after_record": 4, "hall": "B", "count": 0},
        ],
    }
    result = solve(payload)
    brute = brute_force(payload)
    _assert_matches_brute(result, brute)
    assert result["max_kept"] == 2
    assert result["min_removed"] == 2
    # 每组两笔外出只能留一笔；组间独立，所以四笔在全局最优解中均可选可剔。
    assert result["always_removed"] == []
    assert result["always_kept"] == []
    assert result["optional_removed"] == ["a1", "b1", "a2", "b2"]
    plan = result["example_optimal_plan"]
    assert len(plan["kept"]) == 2 and len(plan["removed"]) == 2
    # 两个列表各自仍按原流水位置排列。
    assert plan["removed"] == [rid for rid in ["a1", "b1", "a2", "b2"] if rid in plan["removed"]]


def test_headcount_after_other_group_swipe_uses_global_boundary():
    payload = {
        "halls": ["A", "B"],
        "initial": {"A": 1, "B": 0},
        "doors": [
            {"name": "DA", "connects": [OUT, "A"]},
            {"name": "DB", "connects": [OUT, "B"]},
        ],
        "records": [
            {"id": "a-out", "door": "DA", "from": "A", "to": OUT},
            {"id": "b-in", "door": "DB", "from": OUT, "to": "B"},
        ],
        # 第 2 笔是 B 组刷卡，但 A 的清点位于全局第 2 笔后；它强制保留 a-out。
        "headcounts": [{"after_record": 2, "hall": "A", "count": 0}],
    }
    result = solve(payload)
    assert result["feasible"]
    assert result["always_kept"] == ["a-out", "b-in"]
    _assert_matches_brute(result, brute_force(payload))

    # 先在第 1 笔后要求 A=0（强制保留 a-out），再在 B 组刷卡后的全局第 2 笔
    # 要求 A=1。第 2 笔不改 A，因此最早只能在全局第 2 笔边界失败。
    payload["headcounts"] = [
        {"after_record": 1, "hall": "A", "count": 0},
        {"after_record": 2, "hall": "A", "count": 1},
    ]
    bad = solve(payload)
    assert not bad["feasible"]
    assert bad["failed_headcount"]["ordinal"] == 2
    assert bad["failed_headcount"]["after_record"] == 2


def test_cross_group_failure_uses_global_earliest_and_original_order():
    payload = {
        "halls": ["A", "B"],
        "initial": {"A": 0, "B": 0},
        "doors": [
            {"name": "DA", "connects": [OUT, "A"]},
            {"name": "DB", "connects": [OUT, "B"]},
        ],
        "records": [
            {"id": "a-in", "door": "DA", "from": OUT, "to": "A"},
            {"id": "b-in", "door": "DB", "from": OUT, "to": "B"},
            {"id": "a-out", "door": "DA", "from": "A", "to": OUT},
        ],
        "headcounts": [
            # 原清点表顺序故意先 B 后 A；二者都在全局第 2 笔后。
            {"after_record": 2, "hall": "B", "count": 99},
            {"after_record": 2, "hall": "A", "count": 1},
            {"after_record": 3, "hall": "A", "count": 99},
        ],
    }
    result = solve(payload)
    assert not result["feasible"]
    assert result["failed_headcount"]["ordinal"] == 1
    assert result["failed_headcount"]["after_record"] == 2
    assert [x["ordinal"] for x in result["failed_headcounts_at_boundary"]] == [1, 2]
    assert [x["hall"] for x in result["failed_headcounts_at_boundary"]] == ["B", "A"]


# ---------- 输入合法性 ----------
def test_input_validation_rules():
    from app.solver import ProblemError

    base = {
        "halls": ["A"],
        "initial": {"A": 1},
        "doors": [{"name": "D1", "connects": [OUT, "A"]}],
        "records": [],
        "headcounts": [],
    }
    bad = [
        ({**base, "initial": {"Z": 1}}, "未知展厅"),
        (
            {
                **base,
                "doors": [
                    {"name": "D1", "connects": [OUT, "A"]},
                    {"name": "D1", "connects": [OUT, "A"]},
                ],
            },
            "门名称重复",
        ),
        (
            {
                **base,
                "records": [
                    {"id": "k", "door": "D1", "from": OUT, "to": "A"},
                    {"id": "k", "door": "D1", "from": "A", "to": OUT},
                ],
            },
            "记录号重复",
        ),
        (
            {
                **base,
                "records": [
                    {"id": 2, "door": "D1", "from": OUT, "to": "A"},
                    {"door": "D1", "from": "A", "to": OUT},
                ],
            },
            "缺省序号撞号",
        ),
        (
            {**base, "initial": {"A": -1}},
            "非负整数",
        ),
    ]
    for payload, hint in bad:
        try:
            solve(payload)
            raise AssertionError(f"应当拒绝：{hint}")
        except ProblemError as e:
            assert hint in str(e) or (hint == "缺省序号撞号" and "重复" in str(e))
