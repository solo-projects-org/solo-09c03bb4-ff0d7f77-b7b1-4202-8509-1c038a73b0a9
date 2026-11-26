# 展馆门禁流水核对服务

刷卡过门但未实际通过的记录会让门禁流水与人工点数对不上。本服务接收各厅起始
人数、每扇门连接的两处位置（展厅或室外 `OUT`）、按先后排列的刷卡记录与人工
点数，计算**最少须剔除多少笔记录**才能让流水与全部点数同时对上，并给出：

- `always_removed`：**所有**最优方案都要剔除的原记录号；
- `optional_removed`：**仅部分**最优方案要剔除的原记录号；
- `always_kept`：所有最优方案都保留的记录（辅助信息）；
- `example_optimal_plan`：一份可直接核对的具体最优方案。
- 若不存在任何可行方案，返回从**第几次人工点数**起无法同时对上，并列出该失败
  边界上全部点数及原序号。

求解前会按**本批实际刷卡**给厅分组：一笔 `展厅 ↔ 展厅` 刷卡会把两个厅并入同一
厅组；`展厅 ↔ OUT` 只属于该厅自己的组，OUT 不会把两个厅连起来。门虽然连接两
厅但本批没有实际跨厅刷卡时，也不并组。互不相连的厅组分别做低维 DP，最优保留数
相加、逐笔分类仍按全局最优解判定。各组都遍历完整的全局刷卡边界，因此 A 厅在
B 厅的刷卡之后接受清点时，仍在原来的 `after_record` 位置校验。

## 约束与规则

- 展厅 1~3 个；刷卡记录最多 40 笔；室外统一记作 `OUT`，人数不受约束、不记账。
- 每条记录含 `door`、`from`、`to`，方向必须与该门的两端一致。
- 保留的记录按**原方向、原次序**重放：出发点厅人数 -1、到达点厅人数 +1；
  任何展厅人数在任何时刻都不能跌到 0 以下。
- 人工点数可只清点一个厅，用 `after_record` 注明在第几笔刷卡**之后**清点
  （`0` 表示开门前的初始清点）。每次点数都必须恰好对上。
- 记录号 `id` 可省略，缺省按输入次序取 `1..n`；显式给出的记录号不得重复。

## 算法

先用并查集按本批真实刷卡划分厅组，再在每个厅组内按全局刷卡次序做 0/1 DP；
状态只包含该组各厅的当前人数，多个只与 OUT 往来的厅不再形成笛卡尔积：

- 前向 `F[i][state]`：处理完前 i 笔后处于 state 时最多保留几笔；
- 后向 `B[i][state]`：处理完前 i 笔后处于 state 时，到末尾最多还能保留几笔
  （含全部点数约束）；
- 属于其它厅组的记录在本组中是“人数不变”的步骤，但仍施加该全局边界上的本组
  点数，所以原流水位置不会丢失；
- 对组内第 i+1 笔分别判断它能否被某个**组最优方案**保留或剔除，再由各组最优值
  相加得到全馆最优值。由于厅组之间没有共享状态或约束，一个记录能/不能出现在
  全局最优方案中的判定与组内判定一致；
- 贪心构造各组示例方案后，按原流水位置合并，并在返回前独立重放校验
  （非负 + 全部点数）。

不可行时，每个厅组给出本组第一个被清空的全局边界；取其中最小的
`after_record` 作为全馆最早失败边界，并按原清点表顺序列出该边界上的全部点数。

人数有界：每笔最多让一个厅 +/-1，因此任何状态相对初值的偏移都在 [-n, n]，
n≤40、每组厅数≤3 时状态空间可控。

## 目录结构

```
app/
  main.py      FastAPI 路由、请求/响应模型、输入校验
  solver.py    输入规整 + 厅组划分 + 前后向 DP 求解 + 方案独立校验
tests/
  brute.py     暴力枚举参照实现（2^n 全枚举）
  test_solver.py  场景测试 + 1500 组随机差分测试 + API 端到端测试
benchmarks/
  baseline_solver.py          分厅组前的冻结实现，用于前后对比
  compare_partition.py        同一批 40 笔数据的状态数/内存对比
examples/      可直接试跑的请求与脚本
Dockerfile
docker-compose.yml
```

## 启动方式

### Docker Compose（推荐）

```bash
docker compose up --build
# 服务监听 http://localhost:8000
# 交互式文档：http://localhost:8000/docs
```

### 本地直接运行

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 试跑请求

服务启动后：

```bash
bash examples/try_requests.sh
```

其中 `examples/04_independent_halls.json` 是三个只与 OUT 往来、应被分成三个厅组
的可行示例；`examples/05_group_infeasible.json` 可试跑跨厅组最早失败边界回执。

或手动调用：

```bash
curl -X POST http://127.0.0.1:8000/solve \
  -H "Content-Type: application/json" \
  --data @examples/02_tie_optimal.json

curl -X POST http://127.0.0.1:8000/solve \
  -H "Content-Type: application/json" \
  --data @examples/05_group_infeasible.json
```

请求体示例：

```json
{
  "halls": ["A"],
  "initial": {"A": 1},
  "doors": [{"name": "D1", "connects": ["OUT", "A"]}],
  "records": [
    {"id": 1, "door": "D1", "from": "A", "to": "OUT"},
    {"id": 2, "door": "D1", "from": "A", "to": "OUT"}
  ],
  "headcounts": [{"after_record": 2, "hall": "A", "count": 0}]
}
```

该例两笔记录只能留一笔（留任意一笔后 A 都为 0），最少剔除 1 笔，且两笔都只
在部分最优方案中被剔除：

```json
{
  "feasible": true,
  "total_records": 2,
  "max_kept": 1,
  "min_removed": 1,
  "always_removed": [],
  "optional_removed": [1, 2],
  "always_kept": [],
  "example_optimal_plan": {"kept": [1], "removed": [2]}
}
```

无解时（`examples/03_infeasible.json`）：

```json
{
  "feasible": false,
  "failed_headcount": {"ordinal": 2, "after_record": 3, "hall": "A", "count": 99},
  "failed_headcounts_at_boundary": [
    {"ordinal": 2, "after_record": 3, "hall": "A", "count": 99}
  ],
  "message": "第 2 次人工点数起无法同时对上（第 3 笔刷卡后的清点：第 2 次 A=99）"
}
```

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 健康检查 |
| POST | `/solve` | 求解最小剔除方案；输入结构不合法返回 422 |

完整字段见 `/docs`（Swagger）或 `/openapi.json`。

## 实测结果

- 单元/场景/API 测试：安装 `pytest`、`httpx` 后执行 `pytest tests/ -q`，共 25
  项全部通过；其中含仓库内置的 1500 组随机用例与暴力枚举（2^n 全枚举）的逐字段
  差分对账。另用固定随机种子补跑 5000 组差分，可行/不可行两类情形均一致。
- 真实 uvicorn 进程下用 `examples/` 五个请求实测：可行零剔除、多最优方案分类、
  三个独立厅组合并、不可行定位均符合预期；`/health` 与 `/solve` HTTP 调用正常。
- 分厅组性能对比可复跑：

  ```bash
  python3 benchmarks/compare_partition.py
  ```

  在一批 40 笔、3 个互不相连且只与 OUT 往来的厅、末尾各要求 6 人的数据上：

  | 指标 | 优化前联合 DP | 优化后分厅组 DP | 下降倍数 |
  | --- | ---: | ---: | ---: |
  | F+B 状态层条目总数 | 35,085 | 1,422 | 24.7× |
  | 最大前向单层状态数 | 2,744 | 14 | 196.0× |
  | 最大后向单层状态数 | 343 | 7 | 49.0× |
  | tracemalloc 峰值分配 | 3,238.0 KiB | 67.1 KiB | 48.2× |

  两边求得的 `max_kept=18`、`min_removed=22` 完全一致。进程 RSS 因含 Python
  解释器基础占用，实测约 20.3 MiB → 17.2 MiB（1.2×）。
- 规模冒烟：3 厅 40 笔 + 3 次点数，求解耗时远低于测试中的 5 秒上限；分厅组后
  户外厅班次通常只剩一维状态。

## 待办 / 后续可扩展

- 当前执行环境没有 `docker` 可执行文件或 daemon，未能在本机实跑
  `docker compose up --build`；`docker-compose.yml` 已通过 YAML 解析校验，
  Dockerfile 仍按标准 python:3.11-slim 镜像编写。有 Docker 的环境中使用文首
  的 `docker compose up --build` 即可。
- 暂未做鉴权与限流；若对公网暴露，应加 API Key / 网关层限流。
- 记录号按 JSON 原值回显（整数或字符串均可），未限制其类型。
- 当前 n≤40、厅数≤3；若未来规模显著增大，可进一步压缩无本组记录的全局空步骤，
  或改用带计数的稀疏状态结构。
