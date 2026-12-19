# 解析口径实测结论（W1 解析探针）

- 日期：2026-12-11
- 状态：W1 交付物；W2 按 v2.2 / ADR-0003 修订标注。判优规则依 ADR-0002 决议冻结；id 归一化细则与 `ATTR(key=NET)` 语义已移入待核验清单
- 运行环境：Python 3.13 / pytest 9.2 / 嘉立创EDA专业版 V4.1.128（工程由副本离线解析，未原地读写）

## 结论一：ticket 判优三规则（已冻结）

> **冻结结论**：判优键 =「文档（DOCHEAD uuid）+ 归一化 id」，type 不参与比较；ticket 不同取更大者；ticket 相同比 DOCHEAD 的 `client`，取字典序更大者。旧 2.0 文档「小者保留」作废。

**依据与证据**
1. 官方 V3 格式文档 `https://prodocs.easyeda.com/cn/format/index/`「增删改：只追加，靠最终一致性判优」原文三条，与结论一致。
2. 官方 MD 包内文档 `fixtures/format-v3-official/extracted/lceda-pro-file-format-v3_2025.10.21.md:175-187` 写「client 标识更小的则保留」——与 V3 新页相反；按 ADR-0002「官方新旧两页不一致以 V3 新页为准」，取字典序大者。
3. T0 单测覆盖三条规则：`tests/test_parser.py::test_t0_rule_ticket_larger_wins`、`::test_t0_rule_type_not_in_key`、`::test_t0_rule_equal_ticket_client_lexicographically_larger_wins`（样本：同 uuid、同 id、同 ticket=1，client="1" 与 "2"，结果取 data=2）。

**id 归一化（已冻结，ADR-0004）**：V4.1.128 同版 `TElementId` / `TSingletonElementId` / `TKeyedElementId` 表明 id 是不透明字符串，不能按 16 位 hex 硬校验。冻结口径为去首尾空白、保留大小写、不改写十六进制、不按长度校验，分类按原文。判优键中「文档」以 DOCHEAD 的 `uuid` 标识；同 uuid 不同 client 的 DOCHEAD 块聚合为一份逻辑文档再判优。

**执行命令**
```bash
python -m pytest tests/test_parser.py -q -k "t0 or normalize"
```

## 结论二：网络归并 = 物理导线连通 + 同名归并（严谨模式）

> **冻结结论**：网络由两类连通构成——物理导线连通（`LINE.lineGroup` 指向 `WIRE` id，端点坐标归并）与同名归并（`ATTR(key=NET, parentId=WIRE.id)` 给出导线/总线组网络名，同名跨页视为同一逻辑网络）。解析前声明采用**严谨模式**（一条导线一个网络名）。V4.1.128 同版定义确认 `NET` / `Name` / `Global Net Name` 是不同字段，不预先等价，原文进入 `raw_names`（ADR-0004）。

**依据与证据**
1. 官方《导线/网络》`https://prodocs.easyeda.com/cn/schematic/place-wire/`：专业版网络标签与给导线设名等价；三名（导线名称/网络标识名称/全局网络名）须一致，全局网络名转 PCB 使用；严谨模式下同导线放两网络会触发合并提示，灵活模式（设置-原理图-通用开启"导线多网络"）才允许多个网络互为短路。
2. 本机真实工程 `fixtures/local-v3/sch/555_Breathing_LED/P1.esch2` 实测：90 条 WIRE、90 条 LINE，`LINE.lineGroup` 100% 命中 WIRE id；90 个 `ATTR(key=NET)` 一一对应 90 条 WIRE，无一线多名 → 符合严谨模式特征。
3. 提取结果：21 个网络名（GND/VBUS/VBAT/B_NEG/CC1/…），GND 由 26 条导线同名归并。单测 `tests/test_nets.py::test_physical_wire_connectivity_and_same_name_merge`、`::test_strict_mode_one_net_per_wire`、`::test_raw_names_keep_net_name_keys_separate` 覆盖；字段关系见 ADR-0004。
4. 仅标签承载、无 `LINE` 端点的导线归入 `label_only` 单列（构造样本见 `::test_label_only_detection`）。

**执行命令**
```bash
PYTHONPATH=src python -m ckeeper nets fixtures/local-v3
python -m pytest tests/test_nets.py -q
```

## 数据与复现

- 主 fixture：`fixtures/format-v3-official/`（官方 zip，含规范 md/pdf + `.epro2` 范例；`.epro2` 为 V3 归档，非文件夹式 `.eprj3`，用于规范核对）。
- 补充 fixture：`fixtures/local-v3/`（本机锂电池555工程整体复制副本，单页原理图；非原任务书指定的 CH32V203C8T6，规模不达标，已按 ADR-0002 决议替代）。
- 来源与免责见 `fixtures/README.md`。
- **同一工程跨进程结果一致（W2 改造）**：`tests/test_parser.py::test_real_fixture_reproducible_cross_process` 两次启动独立 Python 进程执行 `ckeeper snapshot`，比对落盘 `state_signature` 与 `tests/golden/local-v3.sha256`，通过；不再使用同进程纯函数连跑两次。

## 未覆盖 / 后续（不属 W1）

- `COMPONENT` 型号/封装字段的跨文档关联（→ partId → DEVICE/SYMBOL/FOOTPRINT）待 W1 后续 model 细化。
- 灵活模式（一线多网络短路）未实现；若工程启用须改声明并记 ADR。
- 坐标/数值/网络名三归一化的完整比对在约束引擎阶段（W3+）落地；W1 仅实现网络名归一化。
- 冲突单测 T0 使用构造样本（真实单客户端工程无 ticket 冲突，实测确认 0 例）；判优规则本身以官方 V3 文档为准，构造样本固定实现。
