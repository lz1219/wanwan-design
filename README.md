# wanwan-design

让编程助手从一句话、原型、截图或已有文档出发，先与人确认会改变结果的选择，再按项目约定完成设计、开发、验证和获准的发布。做到用户要求的阶段就停。只想讨论时可以直接拿到方案。

## 第一次使用

把[项目指引](wanwan-design/AGENTS.md)合并进项目根目录的 `AGENTS.md`，保留团队约定。新会话可以直接问“退货取消后能重新预约，如何避免两名快递员上门？”[取件评审示例](wanwan-design/example.md)展示了取消途中已揽件和回包丢失时该讨论的决定。

需要助手实际接入工程或持续维护需求时，[按项目安装](skills/wanwan-init/references/workflow-update.md#首次安装与检查)对应的 Skill。两个入口可以分别使用。脚本依赖同目录的 Python 模块，安装或更新时保留完整 Skill 目录，命令入口仍为 `wanwan.py` 和 `requirements.py`。

| 交给助手的工作 | 预期交付 |
|---|---|
| “从零建工单项目，先跑通报修，以后接浏览器。” | [wanwan-init](skills/wanwan-init/SKILL.md) 用首条业务链路确定框架和包依赖，给出可重复执行的验证。只要工程约定时先不写实现。 |
| “接手这个服务。接口有 Word、线上契约和旧导出，明天该看哪份？” | 沿原入口核对版本、用途与冲突，区分能确认的内容和仍需访问的来源。 |
| “这些原型里哪些功能该一起做？把方案写进项目。” | [wanwan-design](skills/wanwan-design/SKILL.md) 讨论歧义，按共享规则和验证成本划分需求。更新原记录，新建独立需求时[一起创建设计与任务](skills/wanwan-design/references/requirement-lifecycle.md#新建独立需求)。 |
| “按方案实现，验证后给出发布建议。” | 沿用项目脚本、CI 和专用 Skill，交付实测结果、缺口与恢复条件。部署需有目标环境和相应授权。 |

## 需求编号和收尾

接手时用 `requirements.py --next` 分开查看候选、待验待发布、阻塞和未分类。盘点积压用 `--triage` 清点全部进行中项和共验或合并引用，追加完整任务编号分批核对验收原文。两者都只读，具体判断见[任务收尾](skills/wanwan-design/references/requirement-lifecycle.md#任务收尾)。

采用模板时运行 `python .agents/skills/wanwan-design/scripts/requirements.py --create "用户登录"`。首项为 `docs/design/REQ-000000-用户登录/`，内含设计和任务。将同级的 `sequence.json` 一起提交。拆分独立交付项时加 `--split-from REQ-000000`。已安装的旧项目可以继续使用原格式，需要统一编号时先[预览原地迁移](skills/wanwan-design/references/requirement-lifecycle.md#编号拆分与迁移)。

整理前用 `requirements.py --audit` 找到候选，合并前用 `--merge-preview 来源 目标` 核对重号和引用。先确认现行规则、验收与交接，再[原地归档或恢复](skills/wanwan-design/references/requirement-lifecycle.md#合并和归档)。归档记录保留原路径，退出看板统计，仍可检索。归档命令只写设计头部，手工合并和看板刷新各自核对。

## 团队已有自己的组织方式

保留原规范、工单和交付目录。项目入口链接到对应原件。团队共享验证要求，个人工具和测试账号按需配置在[本机环境](skills/wanwan-init/references/onboarding.md#本机环境)。接入无需迁移整套文档，也不自动启用[需求看板](skills/wanwan-design/references/requirement-lifecycle.md#看板与检查)。

安装清单和扩展在 `.wanwan/`。[更新](skills/wanwan-init/references/workflow-update.md#每次更新)只同步登记的 Skill，项目入口由团队合并差异。旧版先[预览迁移](skills/wanwan-init/references/workflow-update.md#旧名称迁移)。

[设计取舍](DESIGN.md) · [维护与回归](AGENTS.md#验证) · [评测](evals/README.md)
