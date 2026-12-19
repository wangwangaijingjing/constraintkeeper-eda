# ADR-0005：归并器两处显式假设

- 日期：2026-12-19
- 状态：已采纳为 W3-prep 实现假设；若后续真实样本反证，须另记 ADR 修订。

## 假设一：DELETE_DOC 胜出后其内更高 ticket 原子如何处理

- 实现：`DELETE_DOC` 的 `isDelete:true` 在文档级判优胜出后，清空该逻辑文档的 `state`；即使文档内原子 ticket 更高，也不进入有效状态。
- 理由：官方文档说明文档删除是添加删除标识，不直接删除日志数据，用于撤销与一致性维护；文档级删除是高于原子级的状态层，不能被文档内原子 ticket 反向覆盖。
- 撤销路径：只有后续 `DELETE_DOC` 的 `isDelete:false` 在同一个「文档 + DELETE_DOC」判优键上胜出，才恢复文档有效状态。
- 审计：所有原子判优仍保留在 `decisions`，不做物理删除。
- 风险：若编辑器实际语义是“文档删除后仍可凭更高 ticket 原子复活”，本假设会漏报；需用真实多客户端删除/撤销样本验证。

## 假设二：无 id 非单例记录如何处理

- 同版 `TSingletonElementId` 给出的固定单例集合包括 `META`、`CANVAS`、`BOARD`、`ACTIVE_LAYER`、`PREFERENCE`、`PANELIZE`、`RULE_TEMPLATE`、`D3_ATTRIBUTE`、`UNIVERSAL`、`NG_SETTING`。
- 实现：外层没有 `id` 的记录一律按单例处理，判优键取 `type`；若其内层为空，归并层拒绝，不视为“删一条原子”。
- 对带 id 的普通图元，空内层仍按框架级墓碑处理。
- 风险：若未来出现“无 id 但非单例”的新类型，当前实现会把它按 type 聚成一条；需在 `format validate` 或真实样本中发现后扩展类型表。

## 验证

- T9 用例覆盖 `DELETE_DOC` 胜出后元件/网络从有效状态消失。
- `test_delete_doc_false_keeps_document` 覆盖显式撤销。
- `test_meta_empty_inner_rejected` 覆盖单例空内层拒绝。
