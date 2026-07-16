# 启明源码与本地运行

这里是线上启明的脱敏源码副本。为了让路径发现、Prompt 加载和测试保持一致，保留了原项目的编号目录，而没有重新命名核心模块。

## 目录

- `2_architecture/`：架构说明。
- `3_prompt/`：模块化系统提示词与 C0 输出协议。
- `4_model_config/`：模型配置示例；真实 key 不在仓库。
- `11_src/qiming_core/`：Agent Core、上下文、记忆、工具循环与安全护栏。
- `12_frontend/qiming-chat-vue/`：用户端 Vue/PWA。
- `12_frontend/qiming-admin/`：管理员端。
- `13_backend_api/`：FastAPI 路由与自动化测试。
- `14_deploy/`：Docker、本机服务器、Caddy 和 systemd 示例。
- `15_data_runtime/`：只保留空目录说明，启动后自动生成运行数据。

## 准备环境

需要 Python 3.11+、Node.js 和 pnpm。先在 `app` 目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item ".\4_model_config\.env.example" ".\4_model_config\.env"
```

然后编辑 `4_model_config/.env`，至少填写一个 OpenAI-compatible provider 的 API key、Base URL 和模型 ID。示例文件中的路径留空即可，一键脚本会自动设置当前项目路径。

## 一键启动

双击 `启动本地开发环境.bat`，或在 PowerShell 中运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

启动后：

- 后端健康检查：`http://127.0.0.1:8000/api/health`
- 用户端：`http://127.0.0.1:5173`
- 管理员端：`http://127.0.0.1:5174`

首次启动会为两个前端自动安装依赖。停止和重启可使用同目录下另外两个 `.bat`。

## 手动启动与测试

```powershell
$env:PYTHONPATH="$PWD\11_src;$PWD\13_backend_api"
$env:QIMING_PROJECT_ROOT="$PWD"
python -m uvicorn app.main:app --app-dir 13_backend_api --host 127.0.0.1 --port 8000
```

```powershell
python -m pytest
cd 12_frontend\qiming-chat-vue
pnpm install
pnpm build
```

管理员前端同样在 `12_frontend/qiming-admin` 执行 `pnpm install` 和 `pnpm build`。

## 数据与安全

仓库不会提供真实用户、聊天、长期记忆、启明元记忆、日志或任务队列。运行时会在 `15_data_runtime` 下重新建立用户隔离目录。不要提交 `4_model_config/.env`、前端 `.env` 或任何运行时数据。
