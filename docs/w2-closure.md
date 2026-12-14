# W2 口径更新与验收说明（准则 v2.2 / ADR-0003）

## 1. 本轮变更

- 采用准则 v2.2 覆盖 v2.1；决策与边界记录于 `docs/adr/0003-adopt-guideline-v2_2-and-w2-decisions.md`。
- 可公开口径 `docs/rules.md` 升至 v2.2；待核验两条移入 `docs/pending-verification.md`，与冻结规则分区。
- 归并器（`src/ckeeper/parser/merge.py`）：
  - `DELETE_DOC` 单列整份文档删除；空内层显式拒绝，防复活；`isDelete:false` 才是撤销标识。
  - 删除按 type/id 分档：`INSTANCE_ATTR` 空内层删属性覆盖；带 id 普通图元（含真实样本中的 `ATTR`）按 6.3 删一条原子；`META`/`CANVAS` 等单例行空内层拒绝。
  - 删除记录仍参与 ticket 判优；胜出者决定是否进入有效状态。
  - 退化 `ARC`、零长度 `LINE`（`<= 1e-6`）、空文本，以及 `CANVAS.unit` 非小写 `mm/mil` 的胜出记录不计入有效状态。
- 快照器（`src/ckeeper/snapshot.py`, `src/ckeeper/cli.py`）：`snapshot <project> --round N --out ... [--rev L] [--baseline ...] [--ledger ...]`；输出 `round`、`rev`、`state_signature`、元件/网络与空的本阶段约束求值结果。签名不含工程绝对路径与时间戳。
- 测试：`test_normalize_id` 改为记录当前行为；可复现性改为跨进程 golden；新增 T9/T10/T11 与多页跨页归并用例。

## 2. 冻结与待核验边界

已冻结：ticket 三规则、DELETE_DOC 与删除分档、退化图元/非法 unit 过滤、退出码与快照轮次规则。

待核验（取证前不得写成断言或驱动实现决策）：① id 归一化细则；② `ATTR(key=NET)` 是否等于官方“全局网络名”。取证渠道为 `easyeda-format-skill` 的 JSON Schema + `validate-source.js`。多页样本只验证机制，不提供字段语义证据。

## 3. 执行命令与结果

```bash
python -m pytest -q
# 31 passed

PYTHONPATH=src python -m ckeeper inspect fixtures/local-v3 --format json
# docs=52, components=29

PYTHONPATH=src python -m ckeeper nets fixtures/local-v3 --format json
# mode=strict, nets=21

PYTHONPATH=src python -m ckeeper nets fixtures/multi-page-v3 --format json
# nets=22；GND wires=27；sources 含 P1.esch2 与 P2.esch2

PYTHONPATH=src python -m ckeeper snapshot fixtures/local-v3 --round 1 \
  --out <tmp>/snapshot.json --baseline <tmp>/baseline.json --ledger <tmp>/ledger.json
# state_signature=sha256:24b1ca6c8b4e665763ddb2276d2d28996762d74b2ed15d8fe71a596968f734de
```

- 跨进程复现：两次独立 `python -m ckeeper snapshot` 的签名一致，且与 `tests/golden/local-v3.sha256` 一致。
- round 验证：显式 `--round 3` 后，缺省下一轮为 4；`snapshot.json`、`baseline.json`、`ledger.json` 互相引用。
- T9：`DELETE_DOC` 胜出后元件表与网络表均为空，退出码 0。
- T10：重合 `ARC`、零长度 `LINE`、空文本进入 `excluded`，不进入 `state`，退出码 0。
- T11：非法 `CANVAS.unit` 整行丢弃，合法 `mm` 保留，退出码 0。

## 4. 边界

W2 仍不实现约束引擎、工程写回或大模型集成；`constraint_results` 为空数组，留待 W3。所有样本均来自复制副本或派生副本，未原地读写编辑器使用的 `.eprj3`。开发准则与开发文档原件不入库、不上传。
