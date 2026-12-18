# wanwan-design

在动手改代码前，让 AI 核对现有实现和业务原件，画出这次变更影响的路径，告诉你还需要决定什么。

## 选一个入口

| 你现在要做什么 | 从哪里开始 | 项目里会增加什么 |
| --- | --- | --- |
| 先评审一项需求 | [轻量评审](#轻量评审)，不用安装工具 | `AGENTS.md` 中一个小节 |
| 接入工程或分批开发 | [按需安装 Skill](#按需安装-skill)，安装工具需要 Python 3.9+ 和 Git | 所选 Skill、入口说明和 `.ai-workflow.json` |
| 团队决定使用任务看板和结构检查 | [启用看板](skills/wanwan-change/references/requirement-lifecycle.md#首次启用看板)，需要 `wanwan-change` | 选定需求的设计、任务和生成的索引，CI 可选 |

已有工单可以一直沿用。安装 Skill 不会自动创建需求目录或启用 CI。

## 轻量评审

1. 打开 [wanwan-design 评审指引](wanwan-design/AGENTS.md)，把整个小节追加到**目标项目根目录**的 `AGENTS.md`，保留项目原有约定。如果还没有该文件，直接复制这份指引即可。
2. 在支持 `AGENTS.md` 的开发工具里，从目标项目开启新会话。给出工单或需求，像这样提问。

   > 发货要改成队列处理。先帮我看看会影响哪里，还有哪些事要拍板？

3. 先核对 AI 引用的版本，再看它用什么例子验证方案。已有设计图可沿用时，只需补上缺失的关键分支。

评审指引可以单独使用，无需安装 Skill 或创建需求目录。更新时替换 `## wanwan-design` 小节，移除时删掉该小节。这个仓库根目录的 `AGENTS.md` 供维护者使用。

## 一次评审能发现什么

工单 SHIP-17 指定的签批版 rev 3 要求确认面单生成后再把订单标为已发货，并且只通知一次。较新的 rev 4 允许直接重试，但仍是草稿。如果承运商已经生成面单，只是响应超时，按草稿重试就可能产生第二张面单。

| 关键时刻 | 需要核对的事 | 验收时观察什么 |
| --- | --- | --- |
| 面单请求超时 | 承运商能否查回原面单，或按同一个业务键安全重试？ | 恢复后仍只有一张面单 |
| 订单已标为发货，通知失败 | 如何单独恢复通知，避免重新制单？ | 恢复后仍只有一张面单，客户只收到一次通知 |

查看[完整发货评审和 Mermaid 流程图](wanwan-design/example.md)。如果只是修正一条报错文案，直接说明要改的文字和范围即可。

## 按需安装 Skill

[安装与检查](skills/wanwan-onboard/references/workflow-update.md#首次安装与检查)支持单独安装或组合安装。只做需求开发时选 `wanwan-change` 即可。更新工具只同步已登记的 Skill，独立评审指引由项目手动维护。

| 你要做什么 | 从哪里开始 |
| --- | --- |
| 新建 Spring 项目，或接入已有 Java、Python、Node 项目 | [wanwan-onboard](skills/wanwan-onboard/SKILL.md) · [接入已有工程](skills/wanwan-onboard/references/onboarding.md) |
| 沿用人工设计和工单，讨论方案、实施与验收 | [wanwan-change](skills/wanwan-change/SKILL.md) · [复用已有记录](skills/wanwan-change/references/requirement-lifecycle.md#复用已有记录) |
| 上次只做了一半，这次需要继续 | [实施与续做](skills/wanwan-change/references/implementation.md) · [季度月报的两轮设计](examples/quarterly-report/README.md) |
| 进行中的工作混有缺陷、开发、验证和待发布项 | [按下一步分组](skills/wanwan-change/references/requirement-lifecycle.md#按下一步分组)，用 `--phase 待业务验收` 查完整清单 |
| 已采用 wanwan-change 需求模板，需要查任务、依赖或维护看板 | [任务与关系查询](skills/wanwan-change/references/requirement-lifecycle.md#目录与关系) · [看板与 CI](skills/wanwan-change/references/requirement-lifecycle.md#看板与检查) |

已登记的项目可查[更新与回退](skills/wanwan-onboard/references/workflow-update.md#每次更新)和[团队定制](skills/wanwan-onboard/references/workflow-update.md#团队定制预设与扩展)。清单中仍有旧名称的项目需先按[旧名称迁移](skills/wanwan-onboard/references/workflow-update.md#旧名称迁移)安装新名称的 Skill 并迁移定制。

## 验证与维护

当前工作版默认给简短初评。需要展开并发、异常恢复或验收细节时，可直接要求详评。三道合成题中，模型为退款和离线同步补图，沿用了占座原图。[初评对照与局限](evals/VALIDATION.md#初评篇幅与图中路径) · [局部问题对照](evals/VALIDATION.md#设计评审与局部问题)

[设计与取舍](DESIGN.md) · [维护入口与离线回归](AGENTS.md#验证) · [评测方法](evals/README.md) · [PR 回归配置](.github/workflows/pr-regression.yml)
