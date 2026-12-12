# 冷库蒸发器霜层诊断台设计文档

## 1. 项目定位与核心目标

- 应用领域：AI Infra 与底层算法 - 无提示统计不变量排障
- 工程定位：以配对人工参考校正店内霜层读数，稳定区分传感器漂移和真实结霜，并把诊断固化为可领取的冷间除霜任务。
- 目标场景：冷库设备值班员、除霜班组和库温放行员在同一班次内完成诊断、任务领取、除霜后会签和重启复核。

## 2. 系统模块划分与调用入口

| 子系统模块 | 核心职责 | 对外入口 | 核心实现 | 测试套件 |
|---|---|---|---|---|
| `probe_intake` | 探查解析、修订选择与冲突隔离 | `POST /api/diagnose` | `src/frosttrace/probe_intake/` | `tests/test_probe_intake.py` |
| `paired_bridge` | 配对参考与传感器维护代桥接 | `CLI ingest` | `src/frosttrace/paired_bridge/` | `tests/test_paired_bridge.py` |
| `frost_moments` | 单趟中心与离散度摘要 | `CLI demo` | `src/frosttrace/frost_moments/` | `tests/test_frost_moments.py` |
| `drift_diagnosis` | 漂移、真实结霜、等待证据分类 | `CLI demo` | `src/frosttrace/drift_diagnosis/` | `tests/test_drift_diagnosis.py` |
| `defrost_gate` | 单机与成对回路策略预览 | `GET /api/tasks/{id}/release` | `src/frosttrace/defrost_gate/` | `tests/test_defrost_gate.py` |
| `permit_ledger` | SQLite 报告、任务、领取和后会签 | `POST /api/tasks` | `src/frosttrace/permit_ledger/` | `tests/test_permit_ledger.py` |
| `release_desk` | 后会签校验、回路/库温留置与放行证书 | `POST /api/tasks/{id}/release` | `src/frosttrace/release_desk/` | `tests/test_release_desk.py` |
| `invariant_replay` | 重排、切批、时间平移与基准 | `CLI fuzz` / `CLI bench` | `src/frosttrace/invariant_replay/` | `tests/test_invariant_replay.py` |

## 3. 关键边界条件与防错设计

| 边界场景 | 潜在风险 | 本项目设计策略 | 代码实现 | 验证测试 |
|---|---|---|---|---|
| 同一探查多修订与冲突 | 旧值覆盖新值或静默混入两版 | 业务身份只保留最高修订，同修订不同内容拒绝 | `src/frosttrace/probe_intake/intake.py` | `tests/test_probe_intake.py::TestProbeIntake::test_same_revision_conflict_rejects` |
| 人工参考缺失 | 把表观增厚误算为真实结霜 | 输出 `waiting`，不进入候选或任务 | `src/frosttrace/drift_diagnosis/diagnosis.py` | `tests/test_drift_diagnosis.py::TestDriftDiagnosis::test_missing_reference_waits` |
| 维护代混用 | 用换表前后的读数组装无意义配对 | 同代才建立配对，混代保留等待原因 | `src/frosttrace/paired_bridge/bridge.py` | `tests/test_paired_bridge.py::TestPairedBridge::test_mixed_sensor_generation_waits` |
| 大偏移与常数序列 | 中心估计失去精度或离散度计算异常 | 使用中心维护量与零离散保护 | `src/frosttrace/frost_moments/moments.py` | `tests/test_frost_moments.py::TestFrostMoments::test_large_offset_remains_finite` |
| 成对回路只完成一台 | 未完成伙伴被提前当作放行 | 任务成员逐台后会签，未齐备保持留置 | `src/frosttrace/release_desk/desk.py` | `tests/test_release_desk.py::TestReleaseDesk::test_partial_pair_remains_held` |
| 重复领取任务 | 两个班组重复占用同一除霜位 | 任务唯一领取，同号重放，异号拒绝 | `src/frosttrace/permit_ledger/store.py` | `tests/test_permit_ledger.py::TestPermitLedger::test_different_claim_rejected` |

## 4. 核心一致性与工程不变式

- **身份稳定**：探查摘要只由业务身份和选中修订构成，输入顺序与完全重送不改变结果。
- **维护代一致**：基线与当前配对必须来自同一传感器维护代，混代数据只形成等待项。
- **证据可复核**：诊断报告、除霜任务和后会签分别保留摘要、版本与业务编号，重启后从 SQLite 读回。
- **任务范围固定**：任务创建后，蒸发器集合、回路、策略、库温范围和占用槽位不能被后续报告改写；未入波设备以带原因的 `task_deferred` 留置快照持久化。
- **部分完成不等于完成**：成对任务只在全部蒸发器都有有效后会签后进入可放行状态；中途保持回路与库温留置，局部结果仅可只读回看。
- **放行证书可重放**：证书号、策略、回路、蒸发器集合和库温范围固定，重复放行返回同一张证书，重启后状态一致。

## 5. 当前范围与运行边界

- 纯 Python 3.11 标准库，单进程 SQLite WAL 或内存库，可选单容器部署。
- 固定现场策略为 `circuit_pair`，正常任务入口自动签发；`coil`/`circuit_pair` 显式预览和显式波次保留。
- 放行证书由 `release_desk` 在全部后会签合格后写入 SQLite，部分完成的成对任务保持留置。
- 后续可扩展多回路并发任务、后签更正和策略回滚；这些不能复用已领取任务的旧设备范围。

