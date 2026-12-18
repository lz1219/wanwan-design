---
name: wanwan-onboard
description: Initialize a project, establish or repair project development guidance from actual repository evidence, or install, diagnose, and update workflow skills. Use for project initialization, onboarding existing Java, Python, Node, or mixed repositories, maintaining AGENTS.md and development guidance, and workflow installation or maintenance.
---

# wanwan-onboard 接入与工作流维护

## 选择入口

先看目标目录。分清参考项目和交付位置，用源码、构建入口、测试和已有文档判断从哪里开始。空目录或只有说明、脚手架时，保留已有选择，补齐第一个能运行的场景。已有业务代码时从真实链路接手。

## 创建项目

先确定第一个可演示的结果、目录职责、依赖方向和验证入口。多模块项目给出 Mermaid 依赖图。技术栈沿用用户选择和团队基线，新建 Spring 工程按 [Java / Spring](references/java-spring.md) 核对版本和构建工具。参考项目只读，私有配置和业务数据留在原处。

先把必要的工程约定和验证方式写进项目的 Agent 入口或链接到已有规范。再搭最小可运行入口和能在入口损坏时失败的测试。依赖按当前场景引入。只要求方案时交付草案即可。

在新终端按入口从指定目录复跑构建、测试和启动，结束本次启动的进程。核对图和实际依赖，说明要求版本、实测版本和未验范围。修正遗漏的准备步骤和命令。

## 接入已有项目

从用户要做的一件事出发，沿项目入口找到有效的规范、业务原件和任务。从调用入口追到实现和测试，按项目约定验证这条链路。代码说明当前行为，原件说明约定的结果，冲突先查版本和适用范围。

沿用已有文档和目录。只问现状时直接答复。获准整理时，修正过时指引，合并重复信息，保留决定依据和未决事项的位置。能从入口找到代码、约束和验证方法就停止。不要为接入批量重建需求或补历史任务。

- 需要深入探查时看[接入参考](references/onboarding.md)，按栈选 [Java](references/java-spring.md)、[Python](references/python.md)、[Node](references/node.md) 或[其他技术栈](references/README.md)。
- 简短约定放在原有 README 或 AGENTS.md。模块差异多时参考[基础规范](references/base-standards.md)和[开发规范模板](assets/development.md)。区分已验证的事实和待团队决定的新规则。
- 分别说明能改什么、验证过什么、还有哪些限制。需要正式交付接入报告时再用[报告模板](assets/onboarding-report.md)。

## 写入项目和交付

安装、检查或升级工作流时只读[同步参考](references/workflow-update.md)。首次用 `--install` 登记，`--doctor` 离线检查。更新先预览目标提交，无冲突后在授权范围内同步并验证。团队差异放覆盖层、预设或扩展，保留项目自己的入口和记录。
