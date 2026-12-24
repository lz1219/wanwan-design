# wanwan-design

给编程助手一段项目指引，让它在设计时主动画出关键分支，用具体结果和你讨论取舍。小改动直接做，评审只给方案。

## 一分钟接入

把 [这段指引](wanwan-design/AGENTS.md) 追加到项目的 `AGENTS.md`，保留团队约定。已有同名章节时合并差异即可。开一个新会话，拿手头的需求试一遍。无需安装脚本、迁移文档或建任务表。

| 直接交代工作 | 看回答能否帮你做决定 |
|---|---|
| 退货允许取消后重新预约，怎么避免两名快递员上门？ | [取件评审示例](wanwan-design/example.md)画出取消中已揽件、下单超时没拿到编号的处理。 |
| 一张照片投多场比赛，署名顺序和评分怎么存？ | 用 ER 图区分照片和参赛记录，解释为什么同场评委才能给本场作品评分。 |
| 满 99 包邮，109 元订单用 20 元券怎么算？ | 对比券前免运费和券后收运费，指出需要确定的门槛。 |
| 昵称为空时显示短横线，排序和导出保持原样。 | 只处理显示层，验证原始值不变。 |

## 需要更多帮助时

- **新建或接手项目**用 [wanwan-init](skills/wanwan-init/SKILL.md)。新项目确定结构、规范和首个可运行场景，老项目沿已有链路找代码、契约和验证入口。
- **深入评审或分批交付**用 [wanwan-design](skills/wanwan-design/SKILL.md)。把反例沿设计、代码和测试走一遍，核对失败后每一方能否找回结果。需要时可直接点名使用。

从旧版更新时，先用新版 [wanwan.py](skills/wanwan-init/scripts/wanwan.py) [预览命名迁移](skills/wanwan-init/references/workflow-update.md#旧名称迁移)。安装版本与团队扩展统一放在 `.wanwan/`。

两个 Skill 可[分别安装](skills/wanwan-init/references/workflow-update.md#首次安装与检查)。首次安装在缺少指引时追加同一份内容。已有项目[升级](skills/wanwan-init/references/workflow-update.md#每次更新)只同步登记的 Skill，项目指引由团队维护。

已有工单和文档继续沿用。AI 结合功能边界、复杂度、耦合、依赖、风险和验收成本，判断是否拆分以及拆到哪一层。[新建独立需求](skills/wanwan-design/references/requirement-lifecycle.md#新建独立需求)时同时创建 `design.md` 和 `tasks.md`。使用过本仓库模板的项目可继续查[任务看板及 CI](skills/wanwan-design/references/requirement-lifecycle.md#看板与检查)和[旧名称迁移](skills/wanwan-init/references/workflow-update.md#旧名称迁移)。

[设计取舍](DESIGN.md) · [维护与回归](AGENTS.md#验证) · [评测](evals/README.md)
