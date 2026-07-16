# 启明管理后台与 Level 5 上线说明

> 上线日期：2026-07-14

## 访问入口

- 聊天站：`https://dream.qimingbot.com`
- 管理后台（安全入口）：`https://dream.qimingbot.com/admin/`
- 独立后台域名（当前仅 HTTP）：`http://admin.dream.qimingbot.com`
- 健康检查：`https://dream.qimingbot.com/api/health`

`admin.dream.qimingbot.com` 是两层子域名，不在 Cloudflare 免费通用证书的 `*.qimingbot.com` 覆盖范围内。若要独立 HTTPS 域名，应新增并代理 `admin.qimingbot.com`，然后在 Caddy 中复用现有后台站点块。

## 管理员

- 当前管理员用户名：`叶舟夜渡`
- 管理员权限由服务器环境变量 `QIMING_ADMIN_USERNAMES` 和用户记录中的 `role` 双重支持。
- API Key 只写入 `15_data_runtime/secrets/providers/`，管理 API 不返回明文。

## 上下文默认值

- 柔性 token 上限：256,000
- 硬 token 上限：1,000,000
- 最少保留完整对话：20 轮
- 目标保留完整对话：100 轮
- 工具循环预留：16,000 tokens
- 安全余量：8,000 tokens

聊天 JSONL 永久保存；以上参数只决定每次模型调用选取哪些历史消息。

## Level 5 权限

启明以服务器专用用户 `qiming` 运行，拥有应用目录、运行数据、提示词和记忆文件的读写权限，可以：

- 搜索、读取和版本化修改项目文件，包括源码。
- 执行常用 shell 命令和公开网络 HTTP 请求。
- 查询应用日志、usage、systemd 服务状态和服务日志。
- 回滚 `server.write_file_patch` 生成的文件版本。
- 通过最小 sudo 白名单重启启明自己的服务。

仍会阻止磁盘格式化、关机重启、破坏 SSH/防火墙、读取密钥与环境变量、访问私有网络等高风险行为。

## 本地调试

双击项目根目录：

- `启动本地开发环境.bat`
- `停止本地开发环境.bat`
- `重启本地开发环境.bat`

本地地址：

- 后端：`http://127.0.0.1:8000/api/health`
- 聊天前端：`http://127.0.0.1:5173`
- 管理后台：`http://127.0.0.1:5174`

## 服务与回滚

- 后端：`qiming-agent-core.service`
- 异步工具：`qiming-tool-worker.timer`
- Prompt 补丁：`qiming-prompt-patch-worker.timer`
- 每日心跳：`qiming-heartbeat.timer`
- 本次最近备份：`/srv/qiming-agent-core/backups/20260714_100424`

部署脚本：`14_deploy/deploy_server.sh`。脚本会先备份应用、systemd 单元与 Caddyfile，通过 Python 编译和 Caddy 配置验证后才重启服务。
