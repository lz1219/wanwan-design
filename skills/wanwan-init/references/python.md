# Python 接入参考

- 从 `pyproject.toml`、锁文件、`requirements*.txt`、`.python-version` 和 CI 确认 Python 版本、依赖工具及测试环境。存在多个配置时，以实际入口和 CI 为证据。项目可用 uv、Poetry、pip 或其他已配置的工具。
- 从 `[project.scripts]`、`__main__.py`、任务入口、服务启动配置或公开包入口定位真实调用方式。结合测试找一条代表性链路。对 CLI 核对退出码及文件副作用，对数据任务核对样例、重跑和输出。
- 记录从哪个目录、在哪个环境执行项目的命令。例如 CI 使用 `uv run pytest` 就记录该命令。标准库项目若采用 `src/` 布局，核对包安装或导入路径。在未安装包、依赖临时路径的 PowerShell 项目中，从根目录设置 `$env:PYTHONPATH = 'src'` 后运行 `python -m unittest discover -s tests`，把必要设置和入口命令一起写入指引。用新终端复核，避免依赖上次会话残留的环境变量。
