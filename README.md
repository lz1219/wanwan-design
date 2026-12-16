# wanwan-design

让 AI 读懂项目，画清变更。**v0.1.2** 提供一段可直接追加到项目 `AGENTS.md` 的设计评审指引。

## 快速开始

1. 把 [wanwan-design 指引](wanwan-design/AGENTS.md) 的整段内容追加到目标项目根目录的 `AGENTS.md`，保留原有指令。没有该文件时，可直接复制为项目的 `AGENTS.md`。
2. 在目标项目开启一次新会话，给出需求或工单，例如「请评审这次发货变更，先只读核对，告诉我哪些事要决定」。
3. 看回复是否引用了适用的业务依据、核对了当前实现，并用图和可验收的例子说明关键变化。已有可用资料继续沿用。

指引可单独使用。范围明确的小改动可以直接核对代码和测试。评审时，项目已有适用的设计图就先引用，再按需补画本次变更的关键路径。查看[发货评审样例](wanwan-design/example.md)了解实际输出。更新时可替换原 `wanwan-design` 小节，移除时只删该小节。

## Relay 工作流

这个项目帮助开发者与 AI 一起设计软件，把讨论中确认的规则、理由和适用条件留在仓库。下一次改需求时，人可以找到原决定并修订它；换一个 AI 写代码时，它也能找到本项目的开发规范和上次做到哪里。

两个 Skill 合称 **Relay（接力）**：`relay-onboard` 负责接入、开发指引和工作流维护，`relay-change` 负责需求、设计、实施与验收。两个目录仍按职责分开，按需读取，避免把全部参考一次装进上下文。

`relay-onboard` 帮团队从代码、配置和维护者的决定中整理开发指引。新老项目都先确认项目级约定，再按需补充模块差异。缺少明文规范时，AI 根据项目起草首版，由人确认后开发。`relay-change` 帮人用具体场景讨论取舍，把共识写回原设计，再按项目规范实施，把实际结果留在原任务或 PR。小改动沿用已有记录。

第一次了解这套工作方式，可以读[一张季度月报的两轮设计](examples/quarterly-report/README.md)。从“把缺的月份补齐”到“领导想看出哪些月没报”，同一份设计记录两次决定，两个实际工作簿可以并排验收。

## 使用

| 现在要做什么 | 在目标项目里可以直接这样说 |
| --- | --- |
| 第一次接入已有项目 | “用 relay-onboard 找到订单模块的入口和实际验证命令，沿用团队的开发说明。” |
| 改一个已有行为 | “导出应当只含当前筛选结果。先找对应需求，更新受影响的规则和验收。” |
| 从中断处继续 | “接着做导出需求。核对原任务、当前改动和上次验证，完成下一个可验证的结果。” |
| 更新项目里已登记的工作流 | “更新工作流，先预览本项目的定制和上游改动。” |

已有可信的本仓库 Git 副本时，可以从目标项目根目录直接安装并登记版本：

```sh
python <上游副本>/skills/relay-onboard/scripts/workflow_update.py --source <上游副本> --revision <提交或标签> --install relay-onboard relay-change
python <上游副本>/skills/relay-onboard/scripts/workflow_update.py --doctor
```

安装会保留已有项目指令，追加工作流入口，并配置基本检查。预览加 `--dry-run`，Claude Code 加 `--tool claude`。已有定制发生冲突时停止。详细行为见 [安装与更新](skills/relay-onboard/references/workflow-update.md)。

2026-11-26 起两个 Skill 更名为 `relay-onboard` / `relay-change`。旧安装按新名安装后，可用 `--remove project-onboard change-design` 移除旧目录；`--doctor` 会提示旧名，旧名清单的更新会被拒绝，避免把新 front matter 写进旧目录。移除前要求技能文件未被本地修改，团队规则应先迁到覆盖层。

上述命令已安装两个 Skill。若希望个人跨项目调用，也可以把需要的 Skill 整个目录复制到对应工具的个人技能目录。

| 工具 | 个人技能目录 | 仓库技能目录 |
|---|---|---|
| Codex | `~/.agents/skills/` | `.agents/skills/` |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |

以下是从目标工作区调用 `relay-onboard` 的几个示例。

- “用 relay-onboard 在当前空目录创建一个 Spring 后端，使用 Maven。”
- “用 relay-onboard 创建一个 Spring 后端，参考旁边的订单项目的模块组织和测试写法。”
- “用 relay-onboard 接入这个现有 Spring 项目，先探查并给我接入草案。”

## 两条路径

- **创建 Spring 项目**：先确认首个可演示结果、目录职责和开发规范，多模块工程画出依赖方向。在 `AGENTS.md` 等入口记录约定，再生成构建配置、应用入口和基础测试。按团队确认的入口验证，例如仓库的 Gradle Wrapper 或团队统一安装的 Maven。
- **接入已有项目**：根据构建清单、锁文件和 CI 确认工程边界，沿目标模块的一条真实链路核对行为和验证。把日常使用的结论写入既有开发文档，简单项目可直接写进根 `AGENTS.md`。只有冲突、未决事项或分批接入需要持续跟踪时，才长期保留接入摘要。见 [接入探查与交付](skills/relay-onboard/references/onboarding.md)。

首版规范区分已有约束、观察到的习惯和建议的默认做法。影响设计方向的缺口先讨论，局部可逆的建议可随首个需求设计一起审查。已有适用的规范或技术决定就直接引用。见[第一版规范的形成与修订](skills/relay-onboard/references/base-standards.md#第一版规范的形成与修订)。

基础开发规范和 Java / Spring、Python、Node 的探查参考随接入 Skill 分发。接入方案见 [设计说明](DESIGN.md)。

采用仓库 Maven Wrapper（若存在）或 PATH 中 Maven 的项目，可从 Skill 目录运行 `python scripts/maven_preflight.py --project <项目根目录> --java-version 17`，核对实际 JDK。可加 `--verify` 运行完整构建，或在 `--` 后传入项目自己的 Maven 参数。例如 `-- -B -Dtest=ExampleTest test` 可在选定的 JDK 下运行指定测试。

## 从需求到实现

启用 [relay-change](skills/relay-change/) 后，在目标项目里直接描述需求，例如「给看板增加按部门筛选和导出，先出设计」。

需要独立设计时，AI 从 `AGENTS.md` 进入，核对现有行为、调用入口和项目规范，再用 [设计模板](skills/relay-change/assets/design.md) 创建或更新设计。默认位置为 `docs/design/Req-YYYYMMDD-需求名称/design.md`。设计记录业务规则、验收、技术方案和评审决定，按需补充 [技术章节](skills/relay-change/references/design-sections.md)。前后端或多个仓库共同交付同一能力时，共用主设计和验收编号，各模块沿用自己的验证命令。

评审先看一个场景改前和改后的结果、保留的行为、关键风险及待决定的问题。涉及实体归属、多方调用或业务分支时，AI 主动画图或更新已有图，细节仍放在对应设计小节。复审聚焦变化和受影响的验收项。验收时分别核对业务行为与代码约束，结果写回原任务或 PR。

先按变更影响选择工作量。人已明确范围和最终效果的局部变更，可直接实施并验证。新的设计取舍与人审查通过后再实施。已有对应设计且预期变化，就更新原设计中的规则和验收。修复实现偏差时，引用原验收，在任务或 PR 中记录回归结果。需要以后接手的事项留下能从项目找到的记录。高风险变更补充评审、兼容、发布和恢复安排。

当前行为不清时先探查或复现，关键技术假设不明时先做有边界的实验，核实事实后，按已确认的设计实现。新证据可使方案返回调查或调整；已有能力能解决问题时优先说明复用方式。重要决定保留依据、适用条件和重新评估条件，普通细节不增加记录。功能验收通过与实际收益已验证分别说明。

两个 Skill 按职责选择，日常变更不必重复接入项目。设计时读取技术章节，实施或续做时读取 [小步实施与验收](skills/relay-change/references/implementation.md)，新建或演进需求、维护看板时再读取 [需求演进与索引](skills/relay-change/references/requirement-lifecycle.md)。每个实施增量按“选择结果 → 确定验证方法 → 实现 → 验证 → 记录证据 → 下一项”推进，在已有授权内连续工作。实际结果附环境及对应版本或工作区范围，命令和 PR 链接本身不代表通过；局部验证后仍按影响补充整体验收。

评审时可以直接说「把导出范围改成当前筛选结果」，AI 更新原设计并指出受影响的验收项。决定实施时说「按这份设计实现」。换会话时从已有设计、任务和验证证据恢复。跨工作区交接附接手者可访问的分支、提交或 PR，注明最后验证和下一步。

一份设计默认用小节组织。有多个实施增量时拆任务。局部契约或取舍需要单独维护时，把细节移到专题页，从原 `design.md` 链接。专题共用一份验收与任务记录。能够独立交付和维护的业务能力可拆为关联需求。并行变更合并前核对预期、任务引用、编号和生效条件。见 [需求演进与索引](skills/relay-change/references/requirement-lifecycle.md)。

老项目沿用人工设计、已有工单和团队编号。先核对目标版本和实际行为，外部设计引用原章节，只补本次差异。无需迁移历史文档。详见[复用已有记录](skills/relay-change/references/requirement-lifecycle.md#复用已有记录)。

缺少任务入口且需交接或分批验收时，可用[任务模板](skills/relay-change/assets/tasks.md)。同一增量更新原行，完成后保留证据。指定需求的 `--next` 可从完成行带出以 `【交接】` 开头的证据，最多三项。未验工作仍保留活跃任务。详见[任务生命周期](skills/relay-change/references/requirement-lifecycle.md#任务生命周期)。

总看板先列状态计数和全部阻塞，再按需求轮流展示最多五项进行中任务。无人开工时展示待办。展开索引查看各需求、已完成增量和依赖。项目目标和待决定事项可写在生成区上方。升级后用 `--write` 刷新一次，核对差异后运行 `--check`。

采用本模板的项目可用 [看板工具](skills/relay-change/scripts/requirements.py) 刷新或检查 `docs/design/README.md`。例如把 Skill 放进目标仓库的 `.agents/skills/` 后，从目标仓库根目录执行以下命令。辅助脚本使用 Python 3.9 或更新版本。

```sh
python .agents/skills/relay-change/scripts/requirements.py --write
python .agents/skills/relay-change/scripts/requirements.py --check
```

只记得业务关键词时，运行 `python .agents/skills/relay-change/scripts/requirements.py --search "预约退信"` 查找候选需求、验收和关联任务的原行号。已知目录后改用 `--open "Req-YYYYMMDD-需求名称"` 查看未完任务和交接。两者都只读当前文件，无需维护索引副本。已有手写需求索引时，在希望显示看板的位置选定[自动更新区域](skills/relay-change/references/requirement-lifecycle.md#看板与检查)，区域外继续由团队维护。

准备变更公共契约时，用 `--impact "Req-YYYYMMDD-需求名称"` 反查已登记的直接和间接依赖，单独核对版本演进和普通关联。接手时用 `--next` 查看全项目候选和阻塞，追加需求目录名可缩小范围。候选中的待办仍可能有未满足的条件，需回到原任务核对。两种查询均为只读，详见[目录与关系](skills/relay-change/references/requirement-lifecycle.md#目录与关系)。

评审指定需求时，可运行 `python .agents/skills/relay-change/scripts/requirements.py --review "Req-YYYYMMDD-需求名称"`。它检查「需求与验收」中的每条编号是否有关联任务或书面验证安排。覆盖缺口只输出提示，验收结果由实际验证和评审确认。

修改已有需求时，追加 `--base <上次确认的提交>` 可对照工作区，逐条查看增删或改写的预期，以及引用它们的当前任务。例如 AC-1 从「缺月留空」改成「缺月填 0」后，评审者能看到上一轮已完成的 T1，决定需要重跑哪个导出样例。

## 更新工作流

按 [同步参考](skills/relay-onboard/references/workflow-update.md) 在目标项目的 `.ai-workflow.json` 登记上游、启用的 Skill、源提交、文件摘要和验证命令，在 `AGENTS.md` 保留更新入口。以后可说「更新工作流」，让 AI 获取确定版本并使用更新工具预览和应用。出现冲突时保持原状，验证失败时回退，强制中断后可恢复。目标项目继续维护自己的开发规范、构建配置和需求记录。

## 团队定制与检查

已登记的 Skill 保持上游原样，团队差异放在更新工具不管理的路径：

| 类型 | 默认位置 | 用途 |
|---|---|---|
| 覆盖层 | `.ai-workflow/overlays/<名称>.md` | 替换或补充团队规则；模板见 [overlay.md](skills/relay-onboard/assets/overlay.md) |
| 预设 | `.ai-workflow/presets/<名称>.json` | 保存技术栈、JDK、构建命令等首版选择；示例见 [presets](skills/relay-onboard/assets/presets/) |
| 扩展 | `.ai-workflow/extensions/<名称>/` | 新增不 fork 核心的能力或参考 |

根入口说明“先读上游 Skill，再读覆盖层”；覆盖层与上游冲突时停下确认。覆盖层开头声明目标技能和被覆盖的小节，登记后由 `--doctor` 核对：

```sh
python .agents/skills/relay-onboard/scripts/workflow_update.py --register-layer overlay .ai-workflow/overlays/relay-change.md
python .agents/skills/relay-onboard/scripts/workflow_update.py --register-layer preset .ai-workflow/presets/java-spring-team.json
python .agents/skills/relay-onboard/scripts/workflow_update.py --doctor
```

目标技能不存在、被覆盖的文件或小节已改名、预设结构不完整、扩展缺少 `SKILL.md` 时，`--doctor` 报错而不是静默通过。它不判断覆盖层规则本身写得好不好，也不执行其中的命令。更新前先运行，更新后对报错项人工迁移。

采用需求看板的项目可以把只读检查挂到 PR：

```sh
python .agents/skills/relay-change/scripts/ci_gate.py --base "$BASE_SHA"
```

它检查看板时效、任务编号和本次改动需求的验收安排；不运行业务测试，也不证明验收结果已通过。工作流模板见 [design-check.yml](skills/relay-change/assets/design-check.yml)，说明见[需求演进与索引](skills/relay-change/references/requirement-lifecycle.md#ci-里的只读检查)。建议先以非阻断方式运行，再设为 required check。

检查 Skill 自身体积、引用扇出和触发选择：

```sh
python skills/relay-onboard/scripts/skill_audit.py --skills skills
python skills/relay-onboard/scripts/trigger_eval.py --cases evals/trigger_cases.jsonl --predict-command "<本机路由命令> {utterance}" --output <预测.jsonl>
```

前者统计入口 token、可达引用、孤儿文件和 front matter 警告，用于比较版本和控制上下文成本；token 数为估算，不用作计费。后者对每条请求运行本机路由命令，或用 `--predictions` 读取轨迹导出的结果，再计算精确率、召回率和误判。先固定用例、runner 和模型再改描述。目标技术栈的覆盖范围见[接入参考](skills/relay-onboard/references/README.md)，没有参考时按[未知技术栈](skills/relay-onboard/references/onboarding.md#未知技术栈)探查。

## 验证接入包

AI 任务效果使用 [真实任务评测](evals/README.md)，提供 Python CLI、续做、Maven/Spring、Gradle＋Node 的隔离场景和外部验收，可比较原有项目指令、当前版和候选版。脚本测试通过与 AI 任务效果分别记录。

“决定在交接中不被改反、历史不被重写”用独立的[决定接力试验](evals/decision_relay/README.md)检查：固定 A 状态，B 做局部舍入改动，C 改回并保留历史；先校准评分器，再运行模型。

设计深度、图示选择与续做行为另用 [设计工作流评审场景](evals/design-review.md) 检查，评审实际产物和过程，不用标题或图的数量代替质量。

在本仓库根目录运行 `python -B -m unittest discover -s tests`。测试覆盖看板生成、编号与引用校验、Markdown 格式容忍、验收安排提示，以及 Maven 参数和 JDK 环境的传递。更新工具使用隔离 Git 仓库验证预览、定制保留、冲突、回退、中断恢复、旧名迁移、图层登记与上游小节漂移。决定接力和触发评测分别用校准实现和脚本化 runner 验证评分器本身。运行测试需要 Python 和 Git，无需访问网络。

## 当前证据状态

截至 2026-11-23，在本仓库的评测设施上完成了 36 次真实 AI 运行、五组对照。结论要分开看：

| 已观察到 | 没有观察到 |
| --- | --- |
| 装入 Skill 后，接手会话会把规则写进 `docs/design/Req-*/design.md`，并按需求约定组织任务与验收；不装时，同样的规则会写进开发说明或自建的规则文档。 | 单个任务的交付质量、缺陷发现率、评审完整度、跨会话接手是否违反既有决定——五组对照结果一致。 |

- 五组对照的方法、fixture 与工作流摘要、评分器校准和限制，见 [验证记录](evals/VALIDATION.md) 中 2026-11-23 的条目。
- 行为类与语义类场景都已饱和；把比较对象从「装不装 Skill」换成「删掉单条规则」同样没有差异，陷阱做实后仍被三份执行者手工绕过。
- 因此评测集可以继续当回归信号和工具自检用，但**不足以证明工作流提升效果**。新增规则前先确认要解决的失败案例；按本仓库的判据，没有暴露过失败的规则不能宣称必要。

还有三条没被验证的假设，任何一条成立都可能改变上面的结论：更弱的模型或更紧的上下文预算下脚手架才显现作用；单会话看不出差异，但多轮、多需求的长周期里漂移风险不同；跨仓库、多人协作时，记录的组织形态影响的是协作成本而不是单次交付质量。

要接着做对照，前提是固定模型与工具版本、每种配置至少三次、保留原始轨迹（用 `evals/run.py run` 配 runner，而不是像本轮那样用派生会话代办），并让评审独立于执行者。最后两项正是本轮缺少的。

2026-11-24 用 `gpt-6.2-sol` 和独立 CLI 复跑一对冷接手。两组的 B 会话都读取了 A 留下的规则，外部验收各通过 3 项。月份回写另跑六次，基线和候选各 3/3 通过。后续接手可从代码版本、原始轨迹和待验证问题继续。[DeepSeek 接手入口](evals/README.md#deepseek-接手入口) · [本轮记录](evals/VALIDATION.md#2026-11-24--带轨迹的冷接手与月份回写复测)

面向 `main` 的 PR 会自动在 Ubuntu 24.04 / Python 3.9 和 Windows Server 2025 / Python 3.13 上运行同一套测试。[PR 回归配置](.github/workflows/pr-regression.yml)
