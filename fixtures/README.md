# Fixtures 来源说明

本目录存放 W1/W2 解析探针所用的只读样本。**所有工程样本均为复制副本，解析只针对副本离线进行，不原地读写编辑器正在使用的工程**（准则 v2.2 硬约束）。

## 1. `format-v3-official/` — 官方 V3 格式包（主样本来源）

- `lceda-pro-file-format-v3_2025.10.21.zip`：官方 V3 文件格式包，官方明确说明"zip 里面包含范例文件"。
  - 来源：`https://image.lceda.cn/files/lceda-pro-file-format-v3_2025.10.21.zip`
  - 官方说明页：`https://prodocs.lceda.cn/cn/format/index/`（"V3版本的文件格式(zip里面包含范例文件)"）
- `lceda-pro-file-format-v3_2025.10.21.pdf` / `.md`：官方格式规范文档。
  - PDF 来源：`https://image.lceda.cn/files/lceda-pro-file-format-v3_2025.10.21.pdf`
- `extracted/`：上述 zip 解压结果，含
  - 官方范例工程 `【泰山派1F】金手指核心板-改后缀为zip可解压查看结构.epro2`（V3 归档格式，zip 内为 `project2.json` + `.epru`，非文件夹式 `.eprj3`）；
  - 格式规范 md/pdf。
- 注意：官方范例为 `.epro2`（SQLite 归档），而解析器处理的是文件夹式 `.eprj3` 内的日志文档（`.esch2/.epcb2/.epan2`）。本包主要用于格式规范核对与判优规则取证；可解析的日志行样本见下方 `local-v3/`。

## 2. `local-v3/` — 本机 v3 工程副本（可解析日志样本 / 补充 fixture）

- 来源：本机嘉立创EDA专业版工程 `锂电池555呼吸灯板_1796817789619`（报名前练习工程），由用户本机生成。
- 采集方式：整体复制工程目录到本目录后对副本离线解析；原工程位于 `C:\Users\Administrator\Documents\LCEDA-Pro\projects\`，**未被原地读写**。
- 内容：单页原理图（`sch/555_Breathing_LED/P1.esch2`）、PCB（`pcb/PCB1.epcb2`）、面板（`panel/Panel1.epan2`）、工程索引 `.eprj3`。
- 说明：非 W1 原任务书指定的 CH32V203C8T6 四层板（该工程无法核实存在，经 ADR-0002 决议放弃指定）；规模不达标（单页），已在实测结论中注明。

## 2.1 `multi-page-v3/` — W2 派生多页 v3 样本

- 来源：由 `local-v3/` 副本整体复制后派生；未读取或写回编辑器正在使用的原工程。
- 变更：新增 `sch/555_Breathing_LED/P2.esch2`，使用独立 `uuid`，并构造与 P1 同名的 `GND` 网络及 P2 独有网络 `P2_ONLY`。
- 用途：仅验证 W2 跨页同名归并机制与 snapshot 跨页网络表；**不是新采集的真实工程**，也不作为 `ATTR(key=NET)` 字段语义已取证的证据（见 `docs/pending-verification.md` 第 2 条）。

## 3. schema / 校验补充来源（非 fixture，记录备查）

- `easyeda-format-skill`：官方格式 skill 仓库，提供片段级 examples、`validate-source.js`、JSON Schema，作为 schema/校验补充来源。
  - 仓库：`https://github.com/easyeda/easyeda-format-skill`
  - Release zip：`https://github.com/easyeda/easyeda-format-skill/releases/latest/download/easyeda-format-skill_zh-cn.zip`
  - 在线文档：`https://prodocs.easyeda.com/cn/format/index/`
