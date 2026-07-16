# 启明管理员端

独立的 Vue 3 + Vite 管理界面，用于分页查看用户、调整 provider/model/context 配置、查看启明 Home 和触发 heartbeat。所有管理接口仍由后端登录鉴权保护。

```powershell
pnpm install
pnpm dev --host 127.0.0.1 --port 5174
```

生产构建使用 `pnpm build`。本地开发默认把 `/api` 代理到 `http://127.0.0.1:8000`。
