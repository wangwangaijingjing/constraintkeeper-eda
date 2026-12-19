# 守约 ConstraintKeeper-EDA 判定口径

> 本文件版本化存放**可公开的判定口径**，与《开发准则》配套，用于防止 AI 记忆漂移。
> 维护人：项目用户。AI 开发时以本文件与准则记忆为准；两者冲突时暂停并记 ADR。
> 开发文档/开发准则原文本身不入库、不上传。

- 版本：v2.2
- 日期：2026-12-14
- 对应准则：v2.2（经 ADR-0003 采用；v2.1 口径已被覆盖）

## 1. ticket 判优规则（已冻结）

依据官方 V3 格式文档 `https://prodocs.easyeda.com/cn/format/index/`，旧 2.0 文档「小者保留」作废。

1. **判优键** = 「文档 + 归一化 id」，`type` 不参与比较。
2. **ticket 不同** → 保留 `ticket` 更大的那一行。
3. **ticket 相同** → 比较 DOCHEAD 的 `client`，保留**字典序更大**的那一行。

`id` 的归一化细则见第 8 节（V4.1.128 同版取证后冻结，ADR-0004）。官方新旧两页表述不一致时以 V3 新页为准。

## 2. 判定与退出码表（已冻结）

| 判定 | 含义 | 退出码 | 阻断 |
|---|---|---|---|
| KEPT / SYNC | 约束未被改动 / 声明与实际一致 | 0 | 否 |
| DRIFTED | 软约束（warning）被改动 | 1 | 否 |
| MISSING | 声明了但实际未做 | 1 | 否 |
| VIOLATED | 硬约束（error）被破坏 | 2 | 是 |
| OMITTED | 实际改了但声明遗漏 | 2 | 是 |
| MISMATCH | 声明与实际不符 | 2 | 是 |
| 输入 / 解析错误 | 工具自身故障 | 3 | 是 |
| UNABLE | 数据不足、无法核验 | 4 | 默认否 |

- 多类并存取最严重：优先级 `3 > 2 > 1 > 4 > 0`。
- `--strict`：把 warning 级（DRIFTED / MISSING）升为 2。
- `--strict-unable`：把 UNABLE 升为 2。
- CI 落地：`退出码 4 不阻断`须在流水线显式放行；README 给出可复制配置示例。

## 3. 七类约束口径表（已冻结）

每条约束 = 可核验断言 + 元信息（锁定轮次、理由、来源、严重级别）。每类须写全「取值 → 归一 → 断言 → 判定」。

| 类型 | 取值与归一 | 断言 | 不满足时 |
|---|---|---|---|
| footprint_lock | 位号→封装，封装名与立创编号统一 | 与锁定值一致 | 按 severity |
| part_lock | 位号→型号/立创编号，供应商编号统一 | 与锁定值一致 | 按 severity |
| param_range | 位号→参数，单位归一并显式定义容差 | 落于声明区间内 | 按 severity |
| net_name_consistency | 网络名集合，按别名映射归一（VCC/VDD/3V3）；`NET` / `Name` / `Global Net Name` 分字段保留 | 同一网络不出现多个别名 | 按 severity |
| pin_freeze | 位号 + 引脚编号 | 不得接入新网络 / 不得悬空 / 不得改方向（锁定即声明取哪一种） | 按 severity |
| net_topology_lock | 网络→连通集合，按同名归并使用；字段关系见第 9 节 | 连通集合不变 | 按 severity |
| block_scope | 元件→所属分组 id | 元件不出所属分组 | 缺分组数据判 UNABLE |

- 严重级别决定判定：`error → VIOLATED`，`warning → DRIFTED`；依据约束自身 severity，而非基线当时是否满足。
- 双通道：结构化 JSON 模板（可靠、离线、确定性）+ 自然语言（可选模型，解析不出进 UNABLE，不硬判）。

## 4. 解析与工程边界（已冻结）

- `.eprj3` 日志：一行一条，行尾 `|` + LF（不能 CRLF）；DOCHEAD 文件头行只有 type、无 id/ticket，须容错。
- 判优前必须归并出「当前有效状态」，禁止对原始日志直接 diff。
- **禁止原地读写**：解析前先复制工程目录到 `fixtures/` 再对副本离线解析，或确认编辑器未打开该工程；不得对编辑器正在使用的 `.eprj3` 原地读写。
- 防误报三件事：网络名归一化、坐标归一化（原理图 0.01 inch / PCB mil）、数值单位归一（4.7k / 4700 / 4.7kΩ）。
- id 归一化与网络字段关系已由 V4.1.128 同版输出冻结，见第 8/9 节；删除形态冲突见 `docs/pending-verification.md`。

## 5. 删除语义（已冻结，v2.2 / ADR-0003）

1. `{"type":"DELETE_DOC","ticket":N}||{"isDelete":true}`：该 DOCHEAD 文档整份删除，其下所有原子不进入当前有效状态。
2. `DELETE_DOC` 空内层（空串或 `null`）必须显式拒绝，不得解释为“未删除/撤销”，防止已删文档复活；只有显式 `{"isDelete":false}` 表示撤销删除标识。
3. 删除记录（含 `DELETE_DOC`）同样按第 1 节三规则参与 ticket 判优；胜出者决定当前删除状态。
4. `INSTANCE_ATTR` 的内层空（空串；日志中的 `null` 按同一分档处理）表示删属性覆盖。
5. 带 id 的普通图元（真实样本中的 `ATTR`、`VIA` 等）内层空按 6.3 表示“删一条原子”，仍参与判优；实例：`P1.esch2:17`。
6. `META` 内层空串非法，须报错或记 UNABLE，不得静默丢弃；单例/无 id 行（`META`、`CANVAS` 等）不得把空内层当删除。已删除 key 保留审计记录，但不进入 `state`。

## 6. 文件内容 ≠ 编辑器视图（已冻结，v2.2 / ADR-0003）

- 退化图元（首尾重合 `ARC`、零长度/过短 `LINE`、空文本等）在解码端会静默丢弃；归并后不计入有效状态。实现阈值：`LINE` 两端距离 `<= 1e-6` 个文件坐标单位视为零长度。
- `CANVAS.unit` 必须严格为小写 `mm` 或 `mil`；其他值（含 `MM`、缺失）整行丢弃。
- 涉及“数量、是否存在”的判定须注明：文件里写了不等于编辑器视图里有。

## 7. 待核验（非冻结，禁止驱动实现）

见 `docs/pending-verification.md`：当前仅剩“非 INSTANCE_ATTR 空串是否非法”一项。V4.1.128 同版校验器与真实工程均确认带 id 图元的空内层墓碑合法，与用户提出的“仅 INSTANCE_ATTR 接受空串”不一致，已记 ADR-0004，未确认前不得改判。

## 8. id 归一化（已冻结，ADR-0004）

- id 是不透明字符串；`normalize_id` 仅做首尾空白剥离。
- 不折叠大小写、不改写十六进制、不按 16 位 hex 长度校验存量数据。
- 分类按原文：以 `[` 开头为键式 id；类型名/含大写或下划线为固定单例 id；更长且以图元 id 为前缀为复合 id。
- 固定单例 id 由写盘端写死，如 `META`、`CANVAS`、`BOARD`、`ACTIVE_LAYER`、`PREFERENCE`。

## 9. 网络字段关系（已冻结，ADR-0004）

- `ATTR(key=NET)` 是导线 / 总线组的网络名，`parentId` 指向 WIRE/BUS 组 id。
- `Name` 是网络标签 / 网络端口 / 网络标志的网络名。
- `Global Net Name` 是全局网络名，可设在端口 / 网络标志上；设计规则要求它与所连导线 `NET` 一致，但解析层不把三者等同。
- `_NETLABEL_` 是悬浮网络标签。网络条目必须保留 `raw_names` 原文集合。

## 10. 快照签名分层（W3-prep，已冻结）

- 电气签名：元件、引脚→网络归属、网络名与 `raw_names`；漂移判定默认只订阅电气签名。
- 几何签名：端点、`wire id`、`lineGroup id`；仅调试输出，不参与默认漂移判定。
- `state_signature` 兼容字段等同电气签名；`electrical_signature` / `geometry_signature` 同时落盘。
- 台账 `ledger.json` 的约束按各自 `locked_round` 记录，不依赖唯一全局基线；`rebaseline` 必须显式调用并记入台账；同 round 覆盖时向 stderr 告警。
