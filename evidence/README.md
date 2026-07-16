# 证据索引

## DEFINE 与 Eval

- `define_eval/live_eval_before_crisis_guard.json`：安全补丁前的 13 条线上原始结果。
- `define_eval/live_eval_raw.json`：安全补丁后的同集线上结果。
- `define_eval/run_live_eval.py`：可复现实测的脚本。

## 部署与实现

- `deployment/backend_tests.txt`：25 项后端测试结果。
- `deployment/crisis-help-desktop.png`：桌面端“安全与帮助”按需面板。
- `deployment/crisis-help-mobile.png`：移动端 390×844 面板验收；普通聊天页不常驻红色警报。
- `deployment/qiming-agent-mobile-demo.mp4`：手机端公网登录、对话与安全功能演示录屏。
- `deployment/crisis_guard.py`：本轮新增护栏的独立证据副本；正式源码见 `../app/11_src/qiming_core/chat/crisis_guard.py`。

研究资料没有上传。第一版 177 份去标识化摘要只用于需求分析；当前版本结果以这里的线上响应、自动化测试和人工复核为准。
