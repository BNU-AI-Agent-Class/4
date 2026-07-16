# 启明用户端

Vue 3 + Vite + PWA 聊天前端，包含注册登录、分段消息、聊天历史、设置、工具实时状态、按需展开的“安全与帮助”面板和断网安全兜底。

```powershell
pnpm install
pnpm dev
```

默认通过 Vite 把 `/api`、`/uploads` 和 `/avatars` 代理到 `http://127.0.0.1:8000`。需要修改时复制 `.env.example` 为 `.env`。

生产构建：

```powershell
pnpm build
```

API key 不应出现在前端环境变量中。
