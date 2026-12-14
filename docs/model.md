# Model 数据字典（W1 定稿 / W2 修订，v0.2）

> 七类约束的共同地基。W1 定义只读解析所需最小字段集；W2 按准则 v2.2 / ADR-0003 补充删除分档与退化记录过滤。待核验项不与已冻结字段混写。

## Project / 源码文件

- 工程目录（文件夹式 `.eprj3`）：含 `.eprj3` 索引、`.esch2`（原理图页）、`.epcb2`（PCB）、`.epan2`（面板）、`.ecfg`、`.evar`。
- 日志源码文件：`.esch2` / `.epcb2` / `.epan2`，每行一条记录。

## 日志记录（Record）

| 字段 | 类型 | 含义 |
|---|---|---|
| type | str | 外层类型名（DOCHEAD/COMPONENT/ATTR/LINE/WIRE/…） |
| id | str \| None | 判优键中的 id（归一化细则待核验）；DOCHEAD 无 id；单实例行（META/CANVAS）以 type 为键 |
| ticket | int \| None | 逻辑时钟，判优用 |
| outer | dict | 原始外层对象 |
| inner | dict \| None | 内层原子数据；None 表示空内层（空串或 JSON null），是否删除按 type 分档判定，见 `docs/rules.md` 第 5 节 |
| line_no | int | 行号，用于确定性 tie-break 与证据链 |

## 文档（MergedDocument）

按 DOCHEAD 切分，同 uuid 的多个 DOCHEAD 块（不同 client）归并为一份逻辑文档。
字段：`doc_type`、`client`、`uuid`、`doc_index`、`state`（key=判优键 → 胜出 Record）、`deleted`（整份文档删除标识）、`deleted_atoms`（按 key 删除的原子）、`excluded`（退化/非法 unit 被过滤的 key）、`decisions`（判优审计）。

## Component（元件）

| 字段 | 来源 | 说明 |
|---|---|---|
| designator | ATTR(key=Designator, parentId=COMPONENT.id) | 位号 |
| part | ATTR(key=DeviceName/Name) | 型号 |
| footprint | ATTR(key=FootprintName/Footprint) | 封装 |
| lcsc | ATTR(key=LCSC Part Name/LCSC) | 立创编号 |
| value | ATTR(key=Value) | 参数值 |

W1 现状：已从真实工程提取 29 个位号（28 个有效 + 1 个 `?`）；型号/封装字段的跨文档关联（COMPONENT → partId → DEVICE/SYMBOL/FOOTPRINT）属后续细化范围，W1 不写死。

## Net（网络）

| 字段 | 来源 | 说明 |
|---|---|---|
| name | ATTR(key=NET, parentId=WIRE.id) 的 value | 网络名；是否等于“全局网络名”待核验，见 `docs/pending-verification.md` 第 2 条 |
| wire_ids | WIRE.id 集合 | 导线分组 |
| line_groups | LINE.lineGroup == WIRE.id | 物理线段（端点坐标） |
| label_only | 仅标签承载、无 LINE 端点 | 待判定 |

解析模式：**严谨模式**（一条导线一个网络名）。依据官方《导线/网络》文档与本机实测（90 WIRE / 90 NET，无一线多名）。灵活模式（多网络短路）需显式开启，若启用须改声明并记 ADR。

## 归一化

- id：细则待核验。当前实现最小处理为去首尾空白、保留大小写、不做十六进制改写；这不是冻结规则，见 `docs/pending-verification.md` 第 1 条。
- 网络名：去首尾空格、统一小写、`-`/空白 → `_`。
- 坐标：原理图 0.01 inch，PCB mil（W1 仅记录，不做比较）。
