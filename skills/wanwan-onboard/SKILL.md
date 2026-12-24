---
name: wanwan-onboard
description: 初始化新工程、接手已有项目、建立或修正项目开发规范和 AGENTS.md，或安装、检查、升级工作流。适用于 Java、Python、Node 及混合仓库。
---

# wanwan-onboard 接入与工作流维护

## 选择入口

分清交付目录和只读参考。只有说明或脚手架时保留已有选择，从第一个可运行场景开始。已有业务代码就沿真实链路接手。只读咨询直接答复。

## 创建项目

先定目录职责、依赖方向、开发约定和验证命令。多模块用依赖图说明边界。沿用指定技术栈，新建 Spring 工程核对 [Java / Spring](references/java-spring.md)。不复制参考项目的凭据、私有配置或业务数据。

把必要命令和约定放进 Agent 入口或链接原规范。搭最小可运行场景和能暴露入口损坏的测试。在新终端从指定目录验证构建、测试和启动，结束本次启动的进程。说明实测版本和未验范围。

## 接入已有项目

从当前任务追到实现、测试、契约和有效的原始需求。冲突先核对版本和生效范围。找到入口、约束和验证方式即可，不补历史任务。

获准整理时，先区分已跟踪文件、本机资料和外部原件。确认有可恢复版本后再清理历史。就地更新过期结论，保留决定依据、未决事项与证据链接。

- 深入探查见[接入参考](references/onboarding.md)，按栈选 [Java](references/java-spring.md)、[Python](references/python.md)、[Node](references/node.md) 或[其他技术栈](references/README.md)。
- 模块约定有差异时参考[基础规范](references/base-standards.md)和[开发规范模板](assets/development.md)。明确要求书面报告时再用[报告模板](assets/onboarding-report.md)。

## 写入项目和交付

仅在管理工作流时读[同步参考](references/workflow-update.md)。用 `--install` 首次安装，`--doctor` 离线检查。升级先预览确定提交，保留项目入口与团队定制，在授权范围内应用并验证。
