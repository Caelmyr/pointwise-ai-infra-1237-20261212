# 冷库蒸发器霜层诊断台

## 本地运行

需要 Python 3.11 或更高版本，不需要安装第三方包。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
PYTHONPATH=src python3 -m frosttrace --db /tmp/frosttrace.sqlite3 demo
PYTHONPATH=src python3 -m frosttrace fuzz --trials 100
PYTHONPATH=src python3 -m frosttrace bench --readings 2000
```

`demo` 使用库内样例行，给出每个蒸发器的观测变化、校正后结霜量和传感器漂移，并展示单机除霜与成对回路除霜两种现场预览。本冷间的固定现场策略为 `circuit_pair`（同一回路成对除霜）：正常任务入口自动按该策略签发真实任务，`coil`/`circuit_pair` 的显式策略预览仍然保留。

一键复跑两项公开验收（CLI 与 HTTP 同一业务逻辑、固定策略任务链、部分后会签留置与重启复核）：

```bash
PYTHONPATH=src python3 -I scripts/acceptance.py
```

## 业务输入

每条探查记录包含：

- 探查编号与修订号；
- 冷间、蒸发器、制冷回路和传感器身份；
- 传感器维护代；
- `baseline`、`current` 或 `post_defrost` 阶段；
- 店内测得霜层厚度、可选的独立人工参考厚度；
- 采集时刻与来源。

缺失参考使用 `null`、`-`、`N/A` 等占位值。相同探查采用最高修订；最高修订完全相同重送只保留一次；同修订内容不同会拒绝该次输入。

可直接运行：

```bash
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  ingest --input sample_data/probes.json --version 1
```

## 任务流程

诊断报告固定输入摘要、配对参考摘要和统计摘要。正常入口（不带 `--policy`）按固定的 `circuit_pair` 策略自动签发持久任务；显式策略仍可用于值班员驱动的波次，预览不会落库：

```bash
# 正常入口：自动采用固定成对策略，生成 E2+E3 的 circuit_pair 任务
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  settle --report-version 1

# 只预览，不生成任务（两种策略都可预览）
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  preview --report-version 1 --policy coil

# 显式单机策略：只签发 E2，空余槽位不会补给 E3
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  settle --report-version 1 --policy coil

PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  claim --task-id defrost-v1-circuit_pair-E2-E3 --claim-id shift-1
```

任务固定报告版本、报告摘要、策略、回路、蒸发器集合、库温范围和占用槽位，并为每个未入波设备保存带原因的留置快照（`deferred`）。任务按任务号一次性领取：同一领取号重放只返回原回执，换领取号冲突拒绝。后续报告发布不能改写已领取任务的设备范围或会签义务。

除霜后会签从同一条命令行登记，读数必须属于任务内蒸发器且不超过 `0.50 mm`，店内读数与人工参考相差也不得超过该限值：

```bash
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  after-check --task-id defrost-v1-circuit_pair-E2-E3 \
  --evaporator-id E2 --observed 0.35 --reference 0.34 \
  --evidence-id after-e2
```

成对任务只有 E2 完成时，E2 的局部后会签可以读回，但整个 L2 回路和 Z2、Z3 库温保持留置（`held_after_defrost`）；E3 合格后会签齐备后才能形成放行证书：

```bash
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  after-check --task-id defrost-v1-circuit_pair-E2-E3 \
  --evaporator-id E3 --observed 0.30 --reference 0.30 \
  --evidence-id after-e3

PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  release --task-id defrost-v1-circuit_pair-E2-E3
```

放行重放返回同一张证书。超出 `0.50 mm` 的后会签会被拒绝，且不能清除留置。任务、领取、后会签、未完成伙伴和放行状态全部落在 SQLite，进程重启后从同一数据库读回。

## HTTP

启动本机服务：

```bash
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  serve --host 127.0.0.1 --port 24632
```

可用路由：

- `GET /healthz`
- `GET /routes`
- `POST /api/diagnose`
- `POST /api/tasks`（省略 `policy` 即按固定 `circuit_pair` 自动签发）
- `GET /api/tasks`
- `GET /api/tasks/{task_id}`
- `POST /api/tasks/{task_id}/preview`（显式策略预览，不落库）
- `POST /api/tasks/{task_id}/claim`
- `POST /api/tasks/{task_id}/after-check`
- `GET /api/tasks/{task_id}/release`（读取留置/就绪状态）
- `POST /api/tasks/{task_id}/release`（形成或重放放行证书）

`POST /api/diagnose` 的请求体为：

```json
{"version": 1, "payload": {"readings": []}}
```

## 固定策略的取舍（样例波次）

本冷间选择策略 B `circuit_pair`。在样例上它**保住**的是 L2 回路两侧换热对称：E2（2.40 mm 真实结霜、唯一超限）与 E3（1.85 mm、仍在监视）同波除霜，一张任务占用 2 个除霜位，两台后会签齐备后 Z2、Z3 一起放行，避免回路两侧 1.85/2.40 mm 的结霜差继续扩大。它**牺牲**的是 E3 增加一次非门槛所需除霜（约多 30 分钟停机与复温），且 E2 完成后必须等待伙伴，E2 单独完成不会触发放行。显式 `coil` 策略仍可预览或在值班员驱动波次签发，用于对照其“优先恢复 E2 紧迫气流、空余槽位不补给 E3”的代价。

## 样例结果

同一份样本中，E1 的店内观测增加 `2.22 mm`，人工参考只增加 `0.04 mm`，应识别为传感器维护后的表观漂移。E2 的参考增加 `2.40 mm`，应识别为真实结霜并进入候选。E3 在相同 `L2` 回路中增加 `1.85 mm`，尚未超限但会成为成对回路策略的伙伴。

## 可选容器部署

```bash
docker compose up --build
```

Compose 只有一个应用服务，数据库位于容器内文件卷，不依赖外部中间件。

