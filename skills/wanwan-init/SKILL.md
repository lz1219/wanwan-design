---
name: wanwan-init
description: 从零搭工程、划分模块与 package、接手或整理老项目，维护开发规范、项目资料和 AI 入口，区分个人工具与团队流程，安装、检查或更新工作流。
---

# wanwan-init 接入与工作流维护

## 选择入口

先确认工作目录、只读参考与用户要的结果。咨询只答复，要求方案落档时只写约定，要求搭建才实施。按目标模块判断，脚手架可已有技术选择，老仓库也可新增模块。安装或升级只读[同步参考](references/workflow-update.md)，先预览并保留团队定制。

## 创建项目

用首个业务场景和一个失败分支确定包职责、允许的依赖和技术选型。说明下一次新增入口时哪些代码能复用、哪些不能跨边界调用。多模块画依赖图。按[工程边界与规范](references/base-standards.md)记录取舍，沿用指定栈，新建 Spring 工程核对 [Java / Spring](references/java-spring.md)。

搭建时先跑通一条链路，写能暴露业务错误的测试。从新终端复现构建、启动和测试，结束本次启动的进程。不复制参考项目的凭据、私有配置或业务数据。

## 接入已有项目

先读团队和模块入口，按[接入参考](references/onboarding.md)从当前问题追到原件、代码、契约和验证。区分草案、当前生效版本与实际实现。找到足够依据就停，不补历史任务。按需查 [Java](references/java-spring.md)、[Python](references/python.md)、[Node](references/node.md) 或[其他技术栈](references/README.md)。

## 写入项目和交付

按[资料与工具归属](references/onboarding.md#资料与工具归属)选择维护位置。复用团队脚本与专用 Skill，个人路径和 MCP 偏好留在本机。共享约定只维护一处，其他入口用链接。清理前确认原件、跟踪状态和可恢复版本。

缺规范时按需选用[开发规范模板](assets/development.md)。报告实际走通的入口、未验范围和下一步。明确要求书面报告时再用[报告模板](assets/onboarding-report.md)。
