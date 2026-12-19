# W3 前置修订说明（2026-12-19）

## 已完成

- 快照签名分层：电气签名（元件、引脚归属、网络名/raw_names）与几何签名（端点、wire/lineGroup id）分离；默认订阅电气签名，几何仅调试。网络条目新增 `raw_names`。
- `build_model` 与 `collect_nets` 共享一次读取/归并结果；新增字段覆盖率报告。
- 台账：约束按各自 `locked_round` 记录；新增 `rebaseline` 命令；同 round 覆盖向 stderr 告警。
- 同版取证：id 归一化、网络字段关系冻结（ADR-0004）；归并器两处假设记录（ADR-0005）。
- 补 `||""|` 解析用例，确认字符串载荷不是空内层墓碑。

## 实测结论与命令

```bash
python -m pytest -q
# 36 passed

PYTHONPATH=src python -m ckeeper snapshot fixtures/local-v3 --round 1 \
  --out <tmp>/snapshot.json --baseline <tmp>/baseline.json --ledger <tmp>/ledger.json
# electrical_signature=sha256:ffecf1ecc1ec9a44af093bca5ad11e2a8556c73e17371394d9a923ad47cdce5a
# geometry_signature=sha256:f5664ac5aec91dcdc07cd9fc851fe24636ca2f5cbdfef5e98433771900f76154
# field_coverage.total=29, counts=part:3 footprint:0 lcsc:0 value:0
# w3_first_task=component_cross_document_links

lceda-pro doc format --class-name TElementId
lceda-pro doc format --class-name TSchAttr
lceda-pro format validate --file fixtures/local-v3/sch/555_Breathing_LED/P1.esch2 --max-problems 30
# 真实页 error=0；ATTR 空内层合法；||""| 与 ||null| 仅 DATA_NOT_OBJECT warning
```

## 未决问题

- 删除形态：用户要求“仅 INSTANCE_ATTR 接受空串”，但同版校验器与真实 `ATTR` 空内层均判合法；未改判，见 `docs/pending-verification.md`。
- 真实多页 / 灵活模式 fixture：当前会话启动 `lceda-pro` 编辑器进程被安全策略拦截（系统组件黑名单），无法由本会话真实绘制；不得手写日志冒充。

## 下一步

- 用户确认删除形态口径；若维持官方口径则关闭待核验。
- 在允许编辑器启动的终端用 V4.1.128 真实绘制两页工程与灵活模式样本，再回归 nets 与字段核对。
- W3 首项改为打通 COMPONENT→SYMBOL/DEVICE/FOOTPRINT 跨文档关联，补齐 part/footprint 覆盖率与引脚归属。
