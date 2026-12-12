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

`demo` 使用库内样例行，给出每个蒸发器的观测变化、校正后结霜量和传感器漂移，并展示单机除霜与成对回路除霜两种现场预览。当前工作台要求值班员显式选择现场策略后才会生成任务。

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

诊断报告固定输入摘要、配对参考摘要和统计摘要。候选确定后，值班员可用显式策略生成任务：

```bash
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  settle --report-version 1 --policy coil

PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  claim --task-id defrost-v1-coil-E2 --claim-id shift-1
```

除霜后会签从同一条命令行登记：

```bash
PYTHONPATH=src python3 -m frosttrace \
  --db /tmp/frosttrace.sqlite3 \
  after-check --task-id defrost-v1-coil-E2 \
  --evaporator-id E2 --observed 0.35 --reference 0.34 \
  --evidence-id after-001
```

当前版本保存任务、一次性领取和后会签，并准确显示未完成任务；库内策略默认和最终库温放行动作仍是二期接入点。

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
- `POST /api/tasks`
- `GET /api/tasks/{task_id}`
- `POST /api/tasks/{task_id}/claim`
- `POST /api/tasks/{task_id}/after-check`
- `GET /api/tasks/{task_id}/release`

`POST /api/diagnose` 的请求体为：

```json
{"version": 1, "payload": {"readings": []}}
```

## 样例结果

同一份样本中，E1 的店内观测增加 `2.22 mm`，人工参考只增加 `0.04 mm`，应识别为传感器维护后的表观漂移。E2 的参考增加 `2.40 mm`，应识别为真实结霜并进入候选。E3 在相同 `L2` 回路中增加 `1.85 mm`，尚未超限但会成为成对回路策略的伙伴。

## 可选容器部署

```bash
docker compose up --build
```

Compose 只有一个应用服务，数据库位于容器内文件卷，不依赖外部中间件。

