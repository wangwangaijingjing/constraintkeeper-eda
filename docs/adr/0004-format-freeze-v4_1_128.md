# ADR-0004：基于 V4.1.128 同版格式输出冻结 id 与网络字段口径

- 日期：2026-12-19
- 状态：**部分采纳**。id 归一化细则与网络字段关系已冻结；删除形态因官方证据与用户指定口径冲突，暂不冻结。

## 取证命令

```bash
lceda-pro doc format --class-name TElementId
lceda-pro doc format --class-name TSingletonElementId
lceda-pro doc format --class-name TKeyedElementId
lceda-pro doc format --class-name TSchAttr
lceda-pro format validate --file fixtures/local-v3/sch/555_Breathing_LED/P1.esch2 --max-problems 30
```

临时探针（不入库、不作 fixture）对 `ATTR` 与 `INSTANCE_ATTR` 分别构造：

- 空内层：`{"type":"ATTR","id":"a1","ticket":1}|||`
- 字符串载荷：`{"type":"ATTR","id":"a1","ticket":1}||""|`
- JSON null：`{"type":"ATTR","id":"a1","ticket":1}||null|`

## 结论一：id 归一化（已冻结）

`TElementId` / `TSingletonElementId` / `TKeyedElementId` 同版定义表明：

- 普通图元 id 是**不透明字符串**，现行新图元多为随机 16 位小写十六进制，但存量数据含 `e3`、`ie0`、`-1` 等短串，不能按 hex 长度或字符集硬校验。
- id 形态按**原始字符**分类：`[` 开头是键式 id；类型名/含下划线或大写字母是固定单例 id；明显更长且以图元 id 为前缀的是复合 id。
- 固定单例 id 由写盘端写死，如 `META`、`CANVAS`、`BOARD`、`ACTIVE_LAYER`、`PREFERENCE`。

冻结口径：`normalize_id` 只做首尾空白剥离，保留大小写，不做大小写折叠、不做十六进制改写、不按长度校验；分类判断使用原文。对应单测：`tests/test_parser.py::test_normalize_id_records_current_behavior`。

## 结论二：ATTR(key=NET) 与网络字段关系（已冻结）

`TSchAttr` 同版说明明确区分：

- `NET`：导线 / 总线组的网络名，挂在 `parentId` 指向 WIRE/BUS 组 id 的 ATTR 上。
- `Name`：网络标签 / 网络端口 / 网络标志的网络名。
- `Global Net Name`：全局网络名，可设在端口 / 网络标志上；设了它时连接到该标志的导线 `NET` 必须一致。
- `_NETLABEL_`：悬浮网络标签。

因此 `ATTR(key=NET)` **不等同**于全局网络名，也不等同于端口名；它们是不同字段，即使设计规则要求一致也不能在解析层合并。冻结实现：网络条目保留 `raw_names` 原文集合；电气签名订阅网络名与 `raw_names`，几何签名订阅端点与 `wire/lineGroup id`。对应单测：`tests/test_nets.py::test_raw_names_keep_net_name_keys_separate`。

## 结论三：删除形态（未冻结，存在冲突）

同版 `format validate` 实测：

- 真实 `P1.esch2` 严格校验 `error=0`；其中存在真实 `ATTR` 空内层行。
- 临时探针中 `ATTR|||` 与 `INSTANCE_ATTR|||` 均为 `ok=true`、`error=0`。
- `||""|` 与 `||null|` 均为 `ok=true`，但报 `DATA_NOT_OBJECT` warning。

这与用户要求的“仅 INSTANCE_ATTR 接受空串、非 INSTANCE_ATTR 空串非法”不一致。按准则第十五节，官方证据冲突不得自行改写已冻结规则，故本项保持待核验，不把合法形态改判为非法。已补 `||""|` 解析用例，确认它是字符串载荷而非空内层墓碑。

## 后果

- `docs/rules.md` 新增 id 归一化与网络字段关系冻结区；`docs/pending-verification.md` 仅保留删除形态冲突。
- 现有归并器继续保持“带 id 普通图元空内层＝删一条原子”的行为，因为真实工程与同版校验器均确认其合法。
- 若用户确认仍要采用“仅 INSTANCE_ATTR 接受空串”，须另记 ADR 并接受真实 fixture 需按非法/旧数据处理。
