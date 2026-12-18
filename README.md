# wanwan-design

让 AI 接手一个项目时，知道哪些行为必须保留，哪些改动还没发布，下一步该验证什么。

**先用一段[项目指引](wanwan-design/AGENTS.md)试一次真实工作。** 把这一节放进目标项目的 `AGENTS.md`，保留原约定。无需安装工具、迁移旧设计或新建任务表。

## 从一次真实工作开始

在项目里开一个新会话，直接交代工作。不同请求应当在不同位置结束。

| 你可以这样说 | 期望得到什么 |
|---|---|
| 熟悉一下这个项目，现在先做什么？ | 一件有依据的优先事项，区分待开发、待验证和未发布。只读接手无需生成报告。 |
| 同一时间创建的订单偶尔翻页漏行，修一下。 | 复现、修复和回归结果。行为约定没变就不用另建设计。 |
| 发货要改成队列处理，先看看会影响哪里。 | 用样例和图说明失败后会不会重复制单，指出需要决定的重试条件。评审阶段保持只读。 |

[发货评审样例](wanwan-design/example.md)展示了签批版与新草稿冲突时，如何用一次超时判断能否安全重试。

## 按需安装 Skill

[安装与检查](skills/wanwan-onboard/references/workflow-update.md#首次安装与检查)支持单独安装或组合安装。只做需求开发时选 `wanwan-change` 即可。更新工具只同步已登记的 Skill，独立项目指引由项目手动维护。

| 你要做什么 | 从哪里开始 |
| --- | --- |
| 新建 Spring 项目，或接入已有 Java、Python、Node 项目 | [wanwan-onboard](skills/wanwan-onboard/SKILL.md) · [接入已有工程](skills/wanwan-onboard/references/onboarding.md) |
| 沿用人工设计和工单，讨论方案、实施与验收 | [wanwan-change](skills/wanwan-change/SKILL.md) · [复用已有记录](skills/wanwan-change/references/requirement-lifecycle.md#复用已有记录) |
| 上次只做了一半，这次需要继续 | [实施与续做](skills/wanwan-change/references/implementation.md) · [季度月报的两轮设计](examples/quarterly-report/README.md) |
| 进行中的工作混有缺陷、开发、验证和待发布项 | [按下一步分组](skills/wanwan-change/references/requirement-lifecycle.md#按下一步分组)，用 `--phase 待业务验收` 查完整清单 |
| 已采用 wanwan-change 需求模板，需要查任务、依赖或维护看板 | [任务与关系查询](skills/wanwan-change/references/requirement-lifecycle.md#目录与关系) · [看板与 CI](skills/wanwan-change/references/requirement-lifecycle.md#看板与检查) |

已登记的项目可查[更新与回退](skills/wanwan-onboard/references/workflow-update.md#每次更新)和[团队定制](skills/wanwan-onboard/references/workflow-update.md#团队定制预设与扩展)。清单中仍有旧名称的项目需先按[旧名称迁移](skills/wanwan-onboard/references/workflow-update.md#旧名称迁移)安装新名称的 Skill 并迁移定制。

## 可选任务看板

已有工单足够时沿用原系统。确实需要在仓库内追踪分批验收时，再[启用模板看板](skills/wanwan-change/references/requirement-lifecycle.md#首次启用看板)。从目标项目根目录运行以下只读命令。

```sh
python -X utf8 -B .agents/skills/wanwan-change/scripts/requirements.py --next
```

先看项目首页写下的安排，再看任务抽样。指定需求目录名可查看任务表上方的当前交接、证据和依赖。没有写明优先级时，脚本不会替团队排期。

## 验证与维护

[设计与取舍](DESIGN.md) · [维护入口与离线回归](AGENTS.md#验证) · [评测方法](evals/README.md) · [PR 回归配置](.github/workflows/pr-regression.yml)
