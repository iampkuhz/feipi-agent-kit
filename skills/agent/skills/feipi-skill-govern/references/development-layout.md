# 源码维护、测试与行为评估布局

本文件只在创建、维护、评估或审计 skill 时读取。普通业务任务不得把开发目录加入上下文。

## maintenance

Skill 根目录的 `maintenance/` 是源码维护专用目录。新建或本次治理的目标须有非空 `README.md` 维护入口。架构、设计说明按需保存。业务执行必需的知识仍放 `references/`。

只有维护者确实需要查阅 Skill 专有概念、易混对象的边界或兼容含义时，才创建非空的 `<target_skill>/maintenance/terminology.md`，并从该 Skill 的维护入口注明用途和位置。Skill 名称及调用 ID 以入口和注册表为准。仓内跨文件或跨 Skill 的共用术语归入 Kit 根的 `rules/global/terminology.md`。旧 Skill 暂不批量迁移。

普通运行资源（包括说明、参考、脚本、模板和配置）不得依赖源码维护资料。治理 Skill 可显式读取目标源码的维护资料；不能把自己的维护目录当作安装后的运行依赖。

## tests

`tests/` 保存确定性脚本测试、集成测试、fixture、golden，以及仅供这些测试使用的辅助程序和生成器。统一入口是 `tests/run.sh`。测试可以调用 skill 的真实运行脚本；`scripts/`、`references/` 和其他运行资源不能依赖 `tests/`。正式入口或运行脚本调用的程序必须放在安装包内；不能因某段代码被测试覆盖，就把正式运行依赖留在 `tests/`。

## evals

`evals/` 保存真实 Agent 行为用例、判定标准和基线。存在行为用例时使用 `evals/cases.json`；大型输入可放同目录下并使用相对路径引用。实际会话、模型输出、评分和比较报告写入仓库 `tmp/skill-evals/<skill-name>/`。

每条用例至少包含：

- `id`：稳定标识；
- `prompt`：用户可见请求；
- `expected`：必须出现的行为；
- `forbidden`：不得出现的行为。

涉及内容质量时，用原始材料独立制定判定标准，保留能暴露业务损失的输入。存在 fixtures 时注明准备方法；评估者只获得请求、当前 Skill 和原始材料，不提前看到预期答案或修复提示。实际产物、遗漏和验证覆盖由审阅者核对，不能用 cases.json 能解析或关键词匹配宣称语义通过。治理 Skill 的运行方法见其 `evals/README.md`。

## 加载与安装

- 普通 skill 的 `SKILL.md` 不引用 `tests/`、`evals/` 或开发命令。
- 只有 `feipi-skill-govern` 在治理态按需读取目标 skill 的开发目录。
- `scripts/install_skills.sh` 的链接、拷贝及打包内容递归排除 `maintenance/`、`tests/`、`evals/` 、`node_modules/`、`__pycache__/` 和 `.pyc`，包括嵌套位置。链接模式实拷入口文件，只链接无需过滤的运行目录；需要过滤的父目录展开后再安装，确保客户端能发现 Skill 且不泄漏维护资料。
- 沿入口的读取和执行链确认依赖随包安装。校验器检查入口的包内路径字面量及运行 Markdown 的直接包内文件链接。章节锚点、动态路径和项目外链由实际消费者复验。
- 初始化默认创建维护入口和 `tests/run.sh`；只有确有 Agent 行为用例时才创建 `evals/`，不创建空目录。
- Kit 校验命令见 `references/workflow.md`「本仓库的必要检查」。历史布局检查允许未治理的旧 Skill 暂缺维护目录。已有目录须有非空维护入口，已创建的术语表也须非空。
