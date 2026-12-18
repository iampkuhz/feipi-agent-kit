# Multica 需求管理

研发版本的责任边界在[平台操作包](../../feipi-multica-operations/references/engineering-release.md)。联测用 release、general-release 和 ambiguous 三例区分工作流、版本和授权。入口必须先核实项目绑定，普通审查不挂卡。

消费方为 Kit 的 Multica Requirements Manager。受理委托、定位项目、判断工单动作和交接归本包。内容交给通用需求定义，平台命令与读回归平台操作包。更新三者的依赖时一起核对角色的 skills.toml 和工作区技能清单。

[OpenAI 的反馈分流 Agent](https://openai.com/index/introducing-workspace-agents-in-chatgpt/) 和 [Linear 的共享分诊方法](https://linear.app/docs/linear-agent) 支持独立入口复用处理规则。这里没有新增后台采集或自动审批，按 [Multica 的实际工作流](https://multica.ai/docs/workflows) 接手。仅有权限或相似标题都不足以授权变更。

在本目录的上一级运行 `bash tests/run.sh` 核对包依赖和分发。再从 Kit 根运行 `bash skills/collaboration/feipi-multica-operations/tests/run.sh`，检查隔离发布、三包挂载、开场提示、无流程绑定及重跑。按 `evals/cases.json` 在隔离环境分别交给执行者原始请求和入口，判据留给复核者。实机用获准的原卡，从新聊天验证项目、原文、引用、接手人和实际运行次数，不把离线结果当成线上验收。

受管重审由同一需求角色执行，按平台操作包的异常重审章节筛选和交回。联测覆盖版本变化、无变化复评、退修、旧等待和单写交接。正式授权取自原件，重评记录仅作索引。

同版确认范围先按 [OpenAI Agents SDK 的逐项审批](https://openai.github.io/openai-agents-python/human_in_the_loop/) 分离本次动作与恢复上下文。这里只借鉴恢复后仍保留待决项的约束。Multica 的产物、授权和原席均从本卡及本版决定核实。用组件 test_reassessment 的缺产物、错席、重复回执和旧帖升版用例回归。需求席只按原生回执记录复跑，运维端另行读回，禁止用自报零重复替代。
