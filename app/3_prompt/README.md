# Prompt 模块

`active_prompt_manifest.json` 决定正式聊天加载哪些模块。`2_prompt_modules` 保存身份、风格、回复策略、安全底线和工具说明；`2_output_contract` 定义 C0 JSON；`5_prompt_versions` 与 `6_prompt_patch_queue` 为后续版本化自我迭代保留接口。

这里保留了 V10 原文和拆分模块，便于核对拆分过程没有擅自重写原提示词。运行时 Prompt 修改必须通过后端 patch 流程，不直接覆盖基线文件。
