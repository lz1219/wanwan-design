---
name: wanwan-init
description: 从零搭工程、划分模块与 package、接手或整理老项目，维护开发规范、项目资料和 AI 入口，区分个人工具与团队流程，安装、检查或更新工作流。
---

# wanwan-init 项目接入

只讨论时给方案，获准落档或搭建再写入。安装、升级和回滚走[同步参考](references/workflow-update.md)，先预览，保留团队定制。

- **新工程** 用首条业务链和一个失败分支定包职责、依赖方向、框架与验证方式。画出多模块依赖，说明哪些调用禁止跨层。搭建时跑通最小链路和反例测试，从新终端复现启动与验证，关闭本次进程。
- **老工程** 从团队入口追到受影响的原件、代码与测试。区分现行契约、草案和实际行为。证据够用即停，不补历史任务。清理前核对原件和可恢复版本。
- **共享规范** 团队共用命令与验收标准，缺少时用[规范模板](assets/development.md)。项目特有的[本机环境](references/onboarding.md#本机环境)按需复用 `.wanwan/local/`，说明与秘密值分开。

只在相应问题出现时查[架构取舍](references/base-standards.md)、[技术栈](references/README.md)或[资料与工具归属](references/onboarding.md)。明确要求书面报告时用[报告模板](assets/onboarding-report.md)。
