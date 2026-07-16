# FastAPI 后端

`app/main.py` 注册鉴权、聊天、兼容层、heartbeat、prompt patch、工具状态和管理员路由。`QIMING_ENV=local` 时才注册 debug 路由。

从项目 `app/` 根目录启动：

```powershell
$env:PYTHONPATH="$PWD\11_src;$PWD\13_backend_api"
$env:QIMING_PROJECT_ROOT="$PWD"
python -m uvicorn app.main:app --app-dir 13_backend_api --host 127.0.0.1 --port 8000
```

测试：`python -m pytest`。
