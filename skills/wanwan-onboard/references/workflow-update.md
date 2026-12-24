# 更新项目内的工作流

收到「更新工作流」时，使用 [更新工具](../scripts/workflow_update.py)。它只同步项目中登记的 `.agents/skills/<名称>` 或 `.claude/skills/<名称>`，保留项目开发规范、需求和构建文件。需要 Python 3.9+ 和 Git。Git 用于从可信上游副本读取指定版本，目标可以是普通源码目录，使用 `--project` 明确指定其根目录。

当前支持本仓库使用的普通文件（Git `100644`），Python 脚本通过解释器运行。链接、可执行文件模式、仅大小写改名，以及文件与目录相互转换需要人工处理，工具在写入前报告错误。

## 首次安装与检查

准备一个可信的上游 Git 副本，核对 `origin` 和当前提交。从**目标项目根目录**运行。下面的 PowerShell 示例只安装需求开发用的 `wanwan-change`。把第一行路径改成上游副本的实际位置。

```powershell
$source = 'D:\Tools\wanwan-design'
$tool = Join-Path $source 'skills/wanwan-onboard/scripts/workflow_update.py'
$revision = git -C $source rev-parse HEAD
python -X utf8 -B $tool --source $source --revision $revision --install wanwan-change --dry-run
```

预览无冲突后，在同一会话安装并检查。

```powershell
python -X utf8 -B $tool --source $source --revision $revision --install wanwan-change
python -X utf8 -B $tool --doctor
```

在 Bash 中可用以下等价命令，先替换第一行路径，核对预览后再执行最后两行。

```sh
source_dir=/path/to/wanwan-design
tool="$source_dir/skills/wanwan-onboard/scripts/workflow_update.py"
revision=$(git -C "$source_dir" rev-parse HEAD)
python3 -B "$tool" --source "$source_dir" --revision "$revision" --install wanwan-change --dry-run
python3 -B "$tool" --source "$source_dir" --revision "$revision" --install wanwan-change
python3 -B "$tool" --doctor
```

只接入工程时，两处改用 `--install wanwan-onboard`。需要两者时使用 `--install wanwan-onboard wanwan-change`。默认写到 `.agents/skills/`，Claude Code 在预览和安装命令中都加 `--tool claude`，写到 `.claude/skills/`。只装 `wanwan-change` 时，从上游副本运行安装器即可。

工具从 Git 对象取原始内容，避免检出换行转换，安装与版本登记一起提交或一起回退。已有内容相同的文件可复用，内容不同则整次停止。重复安装同一版本会保留本地修改，已登记的不同版本应走更新。

首次安装内置 Skill 时保留原有 AGENTS.md，追加所选提交的 wanwan-design 项目指引和维护入口。已有同名章节或旧版上游没有指引时仅追加维护入口。已有工作流入口的项目保持原样。Claude Code 另在 CLAUDE.md 追加引用。

后续升级只同步已登记的 Skill。旧项目需要新版指引时，对照上游的 `wanwan-design/AGENTS.md` 手动合并同名章节，保留团队约定。

默认配置工作流脚本的启动检查，识别到本工具生成的需求看板时增加看板检查。启动检查只证明脚本能运行，项目验收命令仍按实际约定补充，可用 `--checks-file` 提供完整检查数组。

项目将安装的 Skill 提交到 Git 时，按登记目录保留文件原始字节，避免 Windows 检出时的换行转换被识别为定制。可沿用项目现有属性，或在 `.gitattributes` 中为已启用的目录加 `.agents/skills/** -text` 或 `.claude/skills/** -text`。在一次新检出后用 `--doctor` 核对登记文件。

`--doctor` 默认离线且不执行清单命令，输出 JSON，报告源版本、缺失文件、已修改文件、验证命令是否配置以及中断恢复记录。定制是提示，缺失文件或恢复未完成是错误。它不会访问远端，也不证明版本最新或业务测试通过。无错误退出 0，有错误退出 1。

## 旧名称迁移

| 当前名称 | 可识别的旧名称 |
| --- | --- |
| `wanwan-onboard` | `relay-onboard`、`project-onboard` |
| `wanwan-change` | `relay-change`、`change-design` |

使用新版上游副本中的工具。`--install` 会把旧名映射到当前名称，同一 Skill 只传一个名称。已有清单中的旧名会触发 `--doctor` 警告，普通更新会停止，原目录保持不变。

1. 先保存包含清单、团队定制和已安装文件的完整项目快照。核对上游地址。如果清单仍登记原仓库地址，先核实仓库迁移和来源，再由维护者同步清单的 `upstream` 与上游副本的 `origin`。工具不会自动接受不同来源。
2. 按首次安装命令选择含新目录的提交，只安装项目在用的 Skill。沿用原工具类型，例如 Claude Code 需加 `--tool claude`。新旧目录可暂时并存。
3. 把团队定制迁入新覆盖层或项目文档，更新覆盖层登记、`AGENTS.md`、CI、看板命令和自定义检查中的旧引用。确认新检查可运行，再解除关联旧目录的图层登记。
4. 仅移除清单中实际存在的旧名。例如原先安装了两个 `relay-*` Skill，可用 `--remove relay-onboard relay-change`。移除会删除对应清单项和引用旧路径的检查。遇到本地修改或额外文件，先核实内容已迁移，再恢复原文件或移走额外文件。
5. 运行 `--doctor` 核对目录、检查命令和旧名警告，再运行项目验证。操作中断可用 `--rollback` 恢复未完成事务。若要撤销已成功的迁移步骤，请恢复迁移前的完整快照。

## 已有安装首次登记

项目根目录的 `.ai-workflow.json` 保存上游地址、每个 Skill 的目标目录、源提交、上游文件 SHA-256，以及验证命令。该文件随项目提交。`AGENTS.md` 引用清单，避免重复维护版本号。

1. 获取可信上游的独立 Git 副本，核对 remote 和目标提交。默认上游为 `https://github.com/lz1219/wanwan-design`。凭据交给 Git 凭据管理，不写进 remote、清单或日志。工具读取 Git 对象，不读取副本中尚未提交的修改，也不会自行联网。 更新时使用已检出的目标版本里的更新工具。对于 GitHub 的 HTTPS 仓库地址，末尾可带或省略 `.git`，登记的所有者和仓库名仍需匹配。
2. 找到已安装 Skill 的准确源提交，用下面的命令登记。首次登记要求上游文件与已安装文件逐字节一致，额外的项目文件可保留。换行差异也会被报告。存在定制或源版本不明时先核对差异和历史，不把最新提交猜作旧基线。需要重装基线时先另存定制，准确安装后登记，再恢复已审阅的定制。从 Git 导出提交内容可避免检出时的换行转换。
3. 在清单的 `checks` 中填写已验证的只读检查命令。也可通过 `--checks-file <JSON文件>` 在登记时导入命令数组。没有验证命令时工具允许预览，但拒绝应用更新。

以下示例从目标项目根目录运行。`<上游副本>` 是独立 Git 副本的实际路径，`<已安装源SHA>` 是旧版本提交。

```sh
python <上游副本>/skills/wanwan-onboard/scripts/workflow_update.py --source <上游副本> --revision <已安装源SHA> --register wanwan-change
```

默认目标为 `.agents/skills/wanwan-change`。Claude Code 项目加 `--target .claude/skills/wanwan-change`。其他 Skill 分别登记，目前每个名称只登记一个目标目录。

采用需求看板的项目可在清单中设置：

```json
"checks": [
  {
    "cwd": ".",
    "argv": ["{python}", ".agents/skills/wanwan-change/scripts/requirements.py", "--check"],
    "timeout": 120
  }
]
```

这是清单中的字段片段。`--checks-file` 接收其数组部分。`{python}` 使用运行更新工具的 Python。命令以参数数组直接执行，不经 shell，工作目录相对于目标项目。未采用看板时填写实际启用的检查。检查应验证工作流与现有项目记录的兼容性，不能用 `--write` 修复数据或执行发布、迁移等有副作用的命令。工具只能恢复管理范围内的文件，不能撤销外部命令造成的其他副作用。

## 每次更新

旧版升级时，若预览列出删除 `skill_audit.py`、`trigger_eval.py`，先检查清单的 `checks`、CI 和覆盖层引用。这两个维护工具已移到可信上游副本的 `tools/`，不会安装到目标项目。需要继续审计本项目时，显式传入 `--skills <项目技能根目录>`。先迁移引用和本地定制并保存快照，再应用更新。已完成的更新需用快照还原。

1. 读取目标项目清单。有项目 Git 历史时核对本地状态。从上游获取约定分支或标签，解析为确定的提交 SHA。核对上游变更，尤其是将要运行的脚本。使用独立副本中的更新工具，以便目标项目中的工具本身也能更新。
2. 运行预览。工具按旧上游摘要、本地内容和新上游内容比较，输出新增、修改、删除和保留定制的文件。上游与本地同时修改且内容不同，或上游删除了本地已修改文件时，整次更新停止，所有已登记 Skill 保持原状。人工解决冲突后重新预览。
3. 用户已要求更新且范围明确时，继续用同一个确定 SHA 执行 `--apply`，无需另行确认。工具在写入前创建恢复记录，修改完成后运行清单检查，全部通过才登记新版本。验证失败或普通写入异常时恢复本次修改和旧清单。
4. 记录更新结果、检查结果和保留的定制，按项目流程提交。不要将“更新工具成功”描述为业务功能验收通过。

```sh
python <上游副本>/skills/wanwan-onboard/scripts/workflow_update.py --source <上游副本> --revision <目标SHA>
python <上游副本>/skills/wanwan-onboard/scripts/workflow_update.py --source <上游副本> --revision <目标SHA> --apply
```

项目目录可用 `--project <项目根目录>` 指定。重复更新到同一提交且无新变化时不写文件。

## 团队定制、预设与扩展

已登记的 Skill 目录保持上游原样。团队差异放在上游不管理的路径，更新时只替换 Skill，团队层原样保留：

| 类型 | 默认位置 | 用途 |
|---|---|---|
| 覆盖层 | `.ai-workflow/overlays/<名称>.md` | 替换或补充上游某节团队规则。用[覆盖层模板](../assets/overlay.md)。 |
| 预设 | `.ai-workflow/presets/<名称>.json` | 保存技术栈、JDK、构建命令、严格度等首版选择，减少重复提问。可从[示例](../assets/presets/)复制。 |
| 扩展 | `.ai-workflow/extensions/<名称>/` | 新增不 fork 核心的能力或参考，在项目入口登记并按需读取。 |

根 `AGENTS.md` 说明读取顺序，例如“先读已安装 Skill，再读 `.ai-workflow/overlays/`；覆盖层与上游冲突时停止并请维护者确认”。覆盖层和扩展由项目维护者评审，不随上游自动更新。

覆盖层开头声明目标技能和被覆盖的小节，再登记；预设和扩展也可登记，便于 `--doctor` 统一核对：

```sh
python .agents/skills/wanwan-onboard/scripts/workflow_update.py --register-layer overlay .ai-workflow/overlays/wanwan-change.md
python .agents/skills/wanwan-onboard/scripts/workflow_update.py --register-layer preset .ai-workflow/presets/java-spring-team.json
python .agents/skills/wanwan-onboard/scripts/workflow_update.py --register-layer extension .ai-workflow/extensions/db
python .agents/skills/wanwan-onboard/scripts/workflow_update.py --doctor
python .agents/skills/wanwan-onboard/scripts/workflow_update.py --unregister-layer .ai-workflow/overlays/wanwan-change.md
```

`--doctor` 核对：覆盖层目标技能已安装；`covers` 指向的文件存在；`#标题` 在当前上游 Skill 中仍存在；预设包含 `name`、`stack`、`runtime`、`build.commands` 和 `conventions`；扩展目录有 `SKILL.md`，front matter 名称与目录一致。上游移除或改名被覆盖的小节时报告错误，要求人工迁移，而不是静默失效。它不判断覆盖层规则写得好不好，也不执行其中的命令。

更新只替换已登记的 Skill，不触碰覆盖层、预设和扩展。更新后仍需按覆盖层的“复核条件”重跑受影响验证；`--doctor` 只证明引用位置还在，不证明规则仍适用。

## 中断恢复

写入过程中有 `.ai-workflow-transaction.json` 恢复记录。成功或回退完成后自动移除，不提交该文件。若进程被强制终止，下次更新会停止并提示恢复：

```sh
python <上游副本>/skills/wanwan-onboard/scripts/workflow_update.py --rollback
```

恢复前会核对所有涉及文件。若中断后有人修改了这些文件，工具保留记录和文件并报告冲突，避免覆盖后来的修改。先审阅并另存需要保留的内容，再恢复。同步期间避免其他进程编辑同一 Skill。回退可能留下空目录，不影响文件内容或登记版本。

## 项目入口示例

```md
收到「更新工作流」时，读取根目录 .ai-workflow.json，从登记上游的 main
获取确定提交，使用独立上游副本中的 workflow_update.py 预览差异。
无冲突时应用同一提交并运行清单检查，失败则恢复本次修改。
有中断恢复记录时先恢复。交付更新版本、保留定制和验证结果。
```
