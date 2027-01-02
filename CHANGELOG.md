# 变更记录

## 2027-01-02

- principle-guard-the-context-window v4：按问题补齐源码证据并说明回归范围
- feipi-multica-consult-peer v1：让 Feitato 在同一台执行机核对互询对象，在私聊中用另一模型复核脱敏问题

## 2027-01-01

- feipi-baidupan-retrieve-files v2：增加个人目录盘点、移动改名预览与回读

## 2026-12-29

- feipi-writing-compose-text v8：更名，按读者疑问和作者意图写作验收并整合校订
- feitato-mode v11：复用新写作入口，避免重复校订
- feitato-teach-code v3：新写作入口只校订，保留缺失处理
- feitato-assess-blast-radius v3：按授权选用新写作入口校订
- feitato-record-task-progress v2：沿用已接入的新写作入口校订
- feitato-capture-working-style v2：模式草案沿用新写作入口校订
- feitato-review-technical-docs v2：项目套件随新写作包分发校订规则
- feipi-skill-govern v24：按实际收益决定增删规约并复验退化

## 2026-12-24

- feipi-video-read-url v34：B站独立音轨和按需画面自动切换可用线路

## 2026-12-23

- feipi-video-read-url v33：固定同时间戳音频的转写回归用例

## 2026-12-22

- feipi-video-read-url v32：纯文字取证跳过全部视频帧并保留转写校验
- feipi-xiaohongshu-read-note v12：纯文字取证跳过原图、封面与视频帧

- feipi-baidupan-retrieve-files v1：检索网盘并按需转存和下载分享文件

- 工作台新增可选的生活类 CLI 分组 `life`，百度网盘 `bdpan` 仅在点名或显式选择分组时安装。
- feipi-health-maintain-family-records v5：区分原件、人工资料与本机派生文件

## 2026-12-21

- feipi-health-maintain-family-records v4：纯报告仅建事件清单，合并投递并按大小分流

- 工程交付按本轮候选查回独立验收原帖。发布回放保留用例、逐次动作和原始日志。采样复算区分全程、阶段与墙钟，标出计数来源和缺项。
- Multica 全量发布可同批安装缺失的 Skill 和 Agent，核对角色及挂载后用实际 ID 创建小队和工作流，保留项目原绑定。
- Multica 在合成工作区通过默认发布入口回放角色、普通包和混合升级，核实取消、并发改动和错误回读。
- feipi-video-read-url v31：后台查询和取证，前台手动登录
- feipi-xiaohongshu-read-note v11：后台取证，保留作者主页，区分发布、编辑及采集时间
- Multica 常规升级只核对受管配置，包说明与角色挂载分开核验，项目路由按计划中的角色配置核对，旧状态和等待迁移按关联项目核实。
- 工程四席保留原生 Skill 调用、Worker 和路线，产品版本随项目发行安排启用。
- feipi-multica-operations v18：复核稿件与原帖，按需归版，支持查取验证原件
- feitato-mode-analyst v7：区分约定与现状核证，恢复挂载测试
- feitato-mode-implementer v5：按完整用例名恢复挂载测试
- feitato-mode-verifier v7：引用原件，保留独立实测和反例，恢复挂载测试
- feitato-mode-coordinator v7：按独立覆盖决定补验，恢复挂载测试
- feipi-multica-manage-requirements v3：普通工程需求不再默认查产品版本
- feitato-worker-contract v3：复用本轮原生加载的完整入口正文

## 2026-12-20

- Mac 和 Linux 显式安装会检查并更新受管工具。Mac 的 Node 默认跟随最新 LTS，Linux 保留项目选择。
- Playwright MCP 跟随 npm 最新版，容器构建放宽 Python、FastMCP 和 Playwright 版本限制。
- 工作台按用户安装、升级和检查 OpenCLI，支持稳定版、精确版本及通配范围。
- feipi-video-read-url v30：补帧24张，更新工具，清音频，接入OpenCLI搜索链接
- feipi-xiaohongshu-read-note v10：接入OpenCLI验身份和图序，识别实况照片
- feipi-mermaid-generate-diagram v7：按本地锁文件核对渲染器
- feipi-techreport-ppt-skill v9：放宽压缩库补丁版本限制
- feipi-skill-govern v23：更新依赖，兼容照护手动命令并校验发布
- feipi-pstack-migrate-agent-skills-tmp v6：允许更新计数和审阅依赖

## 2026-12-19

- Linux 终端新增 Neovim、pyenv、nvm 和 SDKMAN!，沿用一期安装入口。容器回归只运行 Alibaba Cloud Linux 3。

- 支持在 Alibaba Cloud Linux 3 的普通账号安装 Linux 终端。新增离线摘要和可并行复验三个发行版的 Podman 命令。

- 新增 `./workbench install linux` 和 `./workbench doctor linux`，支持在 Ubuntu 和 Debian 安装、更新和检查 Zsh 终端配置。

- feipi-multica-operations v17：合并诊断，按项目查在途工单，拆分持续集成测试
- Mac 安装同步更新受管工具，清理旧机额外的 Python 版本要求。

- workbench multica collection 支持 macOS 本机独立采集，完成或异常时触发原席的一次性唤醒。

## 2026-12-18

- feipi-requirements-define-scope v2：区分展示与确认，按实包核对升级来源
- workbench multica 发布前后逐包核对内容，查回未确认导入后再绑定
- feipi-multica-operations v16：归版、退修、重审及新旧流程等待接续
- feipi-multica-manage-requirements v2：核原件、审批、旧帖、首窗及跨轮耗尽，研发自动归版
- feitato-mode-verifier v6：复验用例统一交付列键

## 2026-12-17

- feipi-multica-operations v15：图标、等待、差异交付、返修封存与最新版 CLI 认证分工
- workbench multica 增加 device 命令，允许另一台设备独立接单，隔离原角色、项目与巡检

## 2026-12-16

- feipi-multica-operations v14：统一验收、阻塞恢复和交付
- workbench multica：统一 Cloud 工作流与项目路由，迁入通知入口，按正文与附件核对同版操作包
- feipi-multica-manage-requirements v1：保留原始授权与交付边界
- feipi-requirements-define-scope v1：区分方案验收和后续授权
- workbench multica：新增独立的需求管理员和三个聊天入口

## 2026-12-15

- workbench multica：五个 Agent 与工程 Workflow 切换平台操作入口，工程四席接入原生等待与资源交还
- feipi-multica-operations v13：保护工单编辑，核验依赖、唤醒与接手
- feipi-skill-govern v22：登记 Multica 平台通用入口名称
- feitato-mode v10：切换 Multica 平台操作入口
- feitato-mode-analyst v6：切换 Multica 平台操作入口
- feitato-mode-coordinator v6：切换 Multica 平台操作入口
- feitato-mode-implementer v4：切换 Multica 平台操作入口
- feitato-mode-verifier v5：切换 Multica 平台操作入口
- feitato-worker-contract v2：切换 Multica 平台操作入口

## 2026-12-14

- feipi-video-read-url v28：无字幕视频支持有界视觉采样
- workbench multica：四席共享 Worker，补齐原路线并明确延期与阻塞
- feitato-worker-contract v1：统一受派、回接、暂停与续接
- feitato-mode-analyst v5：接通采样诊断，支持新卡直接启动分析
- feitato-mode-coordinator v5：接通计划、整批交付和持续实验，工程新卡默认启动分析
- feitato-mode-implementer v3：接通原型、现场诊断及单轮实验
- feitato-mode-verifier v4：接通共同取证及原则索引，补人工待决判断
- feipi-multica-manage-tasks v12：按结论编写正文、短进展和交接

## 2026-12-13

- workbench multica：切换四席专属工程入口
- feitato-mode-analyst v2：接通只读调查与需求分析原则
- feitato-mode-coordinator v2：接通接单、交付、等待和续接路线
- feitato-mode-implementer v2：接通实现、修复、自测和候选交接路线
- feitato-mode-verifier v2：接通独立复验及性能、视觉和盲评路线

- feipi-reading-create-bilingual-html v3：补源段覆盖、漏段出页、离线导航和背景
- workbench multica：升级四席 Agent 配置 v2，共用 Feitato Mode
- feitato-mode v9：增加已分派的 Multica 工程阶段
- feipi-multica-manage-tasks v11：明确任务正文及四席交接模板
- feipi-interaction-review-output v4：收紧触发并补齐诊断与复审
- feipi-skill-govern v21：校验业务 Skill 发布记录与安装版本。

## 2026-12-12

- workbench multica：逐角色装配 TOML Skill 绑定及部署预览
- feitato-assess-blast-radius v2：补只读取证及专项交接
- feitato-challenge-design-changes v2：支持单会话独立反证
- feitato-compare-candidates v3：更新独立工程原则引用
- feitato-design-code-structure v2：明确复杂竞案的交接条件
- feitato-mode v8：从独立入口读取工程原则
- feitato-review-code-comments v3：更新独立工程原则引用
- feitato-review-instructions v3：更新独立工程原则引用
- feitato-run-complex-workflow v4：更新独立工程原则引用
- feitato-teach-code v2：支持普通只读走读
- feitato-trace-design-rationale v2：核对机制时先查真实入口
- principle-attack-the-premise v3：恢复独立调用与角色挂载
- principle-boundary-discipline v3：恢复独立调用与角色挂载
- principle-build-the-lever v3：恢复独立调用与角色挂载
- principle-encode-lessons-in-structure v3：恢复独立调用与角色挂载
- principle-exhaust-the-design-space v3：恢复独立调用与角色挂载
- principle-experience-first v3：恢复独立调用与角色挂载
- principle-explain-the-number v3：恢复独立调用与角色挂载
- principle-fix-root-causes v3：恢复独立调用与角色挂载
- principle-foundational-thinking v3：恢复独立调用与角色挂载
- principle-guard-the-context-window v3：恢复独立调用与角色挂载
- principle-laziness-protocol v3：恢复独立调用与角色挂载
- principle-make-operations-idempotent v3：恢复独立调用与角色挂载
- principle-migrate-callers-then-delete-legacy-apis v3：恢复独立调用与角色挂载
- principle-minimize-reader-load v3：恢复独立调用与角色挂载
- principle-model-the-domain v3：恢复独立调用与角色挂载
- principle-never-block-on-the-human v3：恢复独立调用与角色挂载
- principle-outcome-oriented-execution v3：恢复独立调用与角色挂载
- principle-prove-it-works v3：恢复独立调用与角色挂载
- principle-redesign-from-first-principles v3：恢复独立调用与角色挂载
- principle-separate-before-serializing-shared-state v3：恢复独立调用与角色挂载
- principle-sequence-verifiable-units v3：恢复独立调用与角色挂载
- principle-subtract-before-you-add v3：恢复独立调用与角色挂载
- principle-test-behavior-not-implementation v3：恢复独立调用与角色挂载
- principle-type-system-discipline v3：恢复独立调用与角色挂载

- workbench multica：发布工作区 Skill，配置原生工单字段，并先由验证席记录候选，再按实际合入结卡

- workbench multica：显式列出工程角色全部配置字段，并提供工单状态图

- workbench multica：逐角色声明 Skill 入口与禁用名单，默认工程席关闭 Feitato Mode 启动和本机 Skill 继承

- feipi-multica-manage-tasks v10：明确七类操作边界并补官方检索
- workbench multica：统一 Agent、Workflow、合入核验和 Feitato 启动

## 2026-12-11

- feipi-reading-create-bilingual-html v2：原图配中文图解，支持放大及下载

## 2026-12-10

- feipi-reading-create-bilingual-html v1：生成离线中英对照页，支持授权续跑
- feipi-image-localize-text v1：局部汉化图片标签并保留原图
- feipi-video-read-url v27：支持英语字幕、转写和 YouTube 授权续跑
- feipi-writing-refine-text v7：周会提纲支持扫读，默认直接交付成稿
- workbench skills：统一安装明细与汇总的状态配色

## 2026-12-08

- feipi-xiaohongshu-read-note v9：读取网页播放器的独立音频与画面流
- feipi-video-read-url v26：复用独立音频转写与浏览器画面补帧
- feitato-mode v7：接通主动排查，核对派工可写工作区
- feitato-run-complex-workflow v3：按根因接续专项修复与验证

## 2026-12-07

- feitato-compare-candidates v2：改用模式内按需参考
- feitato-navigate-feitato v2：改用模式内按需参考
- feitato-review-code-comments v2：改用模式内按需参考
- feitato-review-instructions v2：改用模式内按需参考
- feitato-run-complex-workflow v2：改用模式内按需参考
- feipi-skill-govern v20：校验用户调用字段并说明宿主差异
- feitato-mode v6：收拢工程原则和类型实践，明确治理入口
- workbench feitato：修复旧套件迁移与项目 TOML 兼容性
- workbench：按提交固定本机审阅与隔离验收
- feipi-video-read-url v25：新增按重点输出的简要摘要，共用来源指纹、引用和语义检查。

## 2026-12-06

- OpenClaw 安装清单统一引用来源仓库的主干，成长日记和照护 Skill 从已提交的 `main` 安装。
- workbench feitato：合并套件许可与归属记录，升级清理旧副本

- feipi-xiaohongshu-read-note v8：收归通用浏览器取证脚本
- feitato-mode v5：规约初始化、派工绑定、冷启动、工作树审计及产物语言
- feitato-review-instructions v1：复验 Harness 引用的正文和消费者

## 2026-12-05

- feipi-video-read-url v24：提前更新会话标题，补齐认证恢复与音频复用
- feitato-control-cli v1：验证真实终端操作及目标退出状态
- feitato-control-ui v1：接入图形验证与网页备用驱动
- feitato-mode v4：接通写作、差异清理和控制，修正 PR 就绪，合并原则索引
- feitato-verify-benchmarks v2：集中测前与采信前的核验门禁
- 移除 Grok 专用操作界面 Skill 及其项目级安装入口
- feitato-statechart v1：统一使用 POSIX 清理并校验测试 PID
- feipi-skill-govern v19：术语表按需创建并验证
- feipi-pstack-migrate-agent-skills-tmp v5：增长门禁、分组发布、Git 差异与进度看板

## 2026-12-04

- feipi-pstack-migrate-agent-skills-tmp v4：同版获批提交、台账窗口配置及引用篇幅复核
- feipi-skill-govern v18：按代表任务分层，保留独立共享规约

## 2026-12-03

- feipi-video-read-url v23：本地语音转写统一经 LiteLLM

- feipi-pstack-migrate-agent-skills-tmp v3：项目级安装、无交互验证、并行上限、留证与接续压缩
- feipi-engineering-feiteto-mode v4：限定项目级安装
- feipi-skill-govern v17：收拢治理规约、校验补漏、图标查询与安装范围

## 2026-12-02

- feipi-pstack-migrate-agent-skills-tmp v1：逐份交审、扩充英文保留词、检查工具随包，项目待办专记收尾
- feipi-skill-govern v16：保留调用范围、复核迁移规约与宿主适配

## 2026-12-01

- feipi-skill-govern v14：明确引用与双向溯源，补齐结构验收交接
- feipi-engineering-feiteto-mode v3：回扫迁移文档，修复独立 Skill 引用

## 2026-11-30

- feipi-skill-govern v13：路径与术语、移动端双语保真、候选溯源

## 2026-11-29

- feipi-skill-govern v12：分层解读与保真审阅、动态压缩、跨文件及文件内并行
- feipi-engineering-feiteto-mode v2：统一 PR 正文行数
- feipi-multica-manage-tasks v9：明确用途、触发与交付
- feipi-interaction-review-output v3：明确用途、触发与交付
- feipi-techreport-ppt-skill v8：明确用途、触发与交付
- feipi-writing-refine-text v6：明确用途、触发与交付
- feipi-drawio-generate-diagram v7：明确用途、触发与交付
- feipi-mermaid-generate-diagram v6：明确用途、触发与交付
- feipi-plantuml-generate-diagram v17：明确用途、触发与交付
- feipi-health-maintain-family-records v3：明确用途、触发与交付
- feipi-xiaohongshu-read-note v7：明确用途、触发与交付
- feipi-video-read-url v22：明确用途、触发与交付

## 2026-11-28

- feipi-skill-govern v11：目录、溯源复跑、取舍查重与保真、通用 Token 计数及宿主图标验收
- feipi-plantuml-generate-diagram v16：扩展元数据、调用策略与图标
- feipi-video-read-url v21：扩展元数据、调用策略与图标
- feipi-xiaohongshu-read-note v6：适配跨技能定位、调用策略与图标
- feipi-engineering-feiteto-mode v1：显式协作、引用溯源、双语审阅与宿主校验
- feipi-multica-manage-tasks v8：适配调用策略与双端图标
- feipi-interaction-review-output v2：适配调用策略与双端图标
- feipi-techreport-ppt-skill v7：适配调用策略与双端图标
- feipi-writing-refine-text v5：适配调用策略与双端图标
- feipi-drawio-generate-diagram v6：适配调用策略与双端图标
- feipi-mermaid-generate-diagram v5：适配调用策略与双端图标
- feipi-health-maintain-family-records v2：适配调用策略与双端图标
- 工作台：集中维护 Codex 图标，发布时按 Skill 复制

## 2026-11-27

- feipi-skill-govern v10：通用迁移规约、路径兼容与逐份审阅

## 2026-11-26

- 工作台增加 Codex 用户档位、项目初始化和开发、审阅、验证会话简报。

## 2026-11-25
- feipi-video-read-url v20：统一 oMLX 端口与语音模型
- feipi-xiaohongshu-read-note v5：接入统一语音转写
- 工作台：统一 OpenClaw 语音转写模型

## 2026-11-21

- feipi-multica-manage-tasks v7：改用 Cloud 绑定，移除自建冒烟测试

## 2026-11-19
- feipi-skill-govern v9：补全重构退出、脚本归位与初始化规则
- 工作台：移除个人项目绑定，统一 Podman 图表服务
- feipi-plantuml-generate-diagram v15：只读预检与新版字宽兼容

## 2026-11-16
- feipi-interaction-review-output v1：交付交互审查与汇报前复审

## 2026-11-15
- feipi-techreport-ppt-skill v6：修复演示编译与多页预览完整性
- feipi-drawio-generate-diagram v5：预检回执准确记录只读启动策略
- feipi-plantuml-generate-diagram v14：首次启动仅监听本机地址
- feipi-mermaid-generate-diagram v4：修复新 Mac 的 Chrome 发现与隔离运行说明

## 2026-11-12
- feipi-skill-govern v8：隔离维护资料并重构功能契约与效果验收
- feipi-multica-manage-tasks v6：同步通用协作约束与真实平台回归

## 2026-11-11
- feipi-multica-manage-tasks v5：原生任务解耦与分步回执恢复

## 2026-11-10
- feipi-multica-manage-tasks v4：增加本机 CLI 项目清单、概览、建项、更新与资源管理

## 2026-11-09
- feipi-xiaohongshu-read-note v4：测试路径改用系统接口生成
- feipi-skill-govern v7：补齐路径与双平台校验
- feipi-techreport-ppt-skill v5：移除安装路径、修复脚本语法并隔离测试产物
- feipi-writing-refine-text v4：测试改用系统 grep
- feipi-drawio-generate-diagram v4：临时套接字路径动态生成
- feipi-mermaid-generate-diagram v3：浏览器路径自动发现
- feipi-plantuml-generate-diagram v13：校验兼容系统 Bash 与 grep
- feipi-multica-manage-tasks v3：测试移除 ripgrep 依赖
- feipi-video-read-url v19：脚本兼容系统 grep、安装路径与独立临时目录
- feipi-dingtalk-send-webhook v6：移出技能及分发清单
- Makefile skills 安装目标统一命名为 `install-skills`；`install-links` 保留为兼容别名

## 2026-11-06
- feipi-health-maintain-family-records v1：家庭健康归档核验与双端命令
- 安装器与工作台支持按客户端和单个 skill 发布，定向安装保留其他入口

## 2026-11-05
- feipi-techreport-ppt-skill v4：固定依赖独立缓存与安装后运行验收
- feipi-mermaid-generate-diagram v2：固定依赖按需准备与跨客户端复用
- 安装器：排除本地依赖，先比较再复制并加速扫描
- 安装器：稳定来源标记与链接比较，避免跨 umask 重复更新
- feipi-multica-manage-tasks v2：补齐项目定位与 Codex 协作交付闭环
- feipi-video-read-url v18：本地媒体、停顿切口与转写来源校验

## 2026-11-04
- feipi-video-read-url v17：双档转写、认证计时与连续停顿切分
- 工作台集成：合并全部组件，回收较新Multica声明，验收按启用角色执行

## 2026-10-31
- 统一工作台：引入现有 Mac/Multica/OpenClaw/OpenClash 源码，增加 workbench/develop、选择性配置回收、私有备份与回退；完成当前机器和路由器接管，证据见 docs/workbench-validation.md
- feipi-multica-manage-tasks v1：新增任务记录、派发与持久交接

## 2026-10-29
- 安装输出按目标分组并区分新增、更新、跳过与警告；默认精简未变更明细，增加 `VERBOSE=1`、终端颜色/粗体及即时失败日志
- feipi-mermaid-generate-diagram v1：新增六类图生成与本地图包验收

## 2026-10-28
- feipi-video-read-url v13：分层摘要、逐项风险检查与字幕编号选帧
- feipi-xiaohongshu-read-note v3：视频分支同步字幕驱动的有限选帧
- feipi-video-read-url v12：首帧与字幕驱动的0–5帧决策、累计预算门禁
- feipi-video-read-url v11：编号证据生成摘要，批量报告引用错误

## 2026-10-25
- feipi-video-read-url v10：通用补帧与覆盖复核，分离领域策略
- feipi-xiaohongshu-read-note v2：补齐图文摘要逐项复核

## 2026-10-24
- feipi-video-read-url v9：支持小红书与关键帧分层取证
- feipi-xiaohongshu-read-note v1：新增笔记原文与顺序原图提取

## 2026-10-20
- feipi-writing-refine-text v3：增加重点提炼与自然回复，按对话目的和关系选取信息，补充立场、承诺、共享背景及语气边界测试
- feipi-writing-refine-text v2：先判断阅读任务与内容关系，由 AI 完成文本验收，补充保真、误报与交接回归
- feipi-drawio-generate-diagram v3：准备下载低速检测、宿主代理功能验证与一次回退，初始化和构建超时请求用户确认

## 2026-10-19
- feipi-drawio-generate-diagram v2：补齐首次环境准备与复检、保留 Podman 具体错误、增加有界健康等待及环境回归

## 2026-10-18
- feipi-video-read-url v8：严道图文视频、身份摘要及转写兼容

## 2026-10-16
- feipi-writing-refine-text v1：分离诊断与修复，补充保真与误报测试

## 2026-10-15
- feipi-drawio-generate-diagram v1：新增本地作图、Podman 渲染与验证

## 2026-10-14
- feipi-plantuml-generate-diagram v12：补齐组件图渲染遮挡门禁与定点修复

## 2026-10-11
- feipi-plantuml-generate-diagram v11：修复计时闭环与只读预检诊断
- feipi-patent-generate-innovation-disclosure：移除仓库维护与注册入口
- feipi-skill-govern v6：清理已移除专利 skill 的示例引用

## 2026-10-10
- feipi-plantuml-generate-diagram v10：统一文本转义与六图型覆盖校验

## 2026-09-28
- feipi-video-read-url v7：补齐视频身份与聊天标题闭环

## 2026-09-21
- feipi-skill-govern v5：修复过滤安装与入口发现

## 2026-09-16
- feipi-patent-generate-innovation-disclosure v10：分离测试与行为评估
- feipi-skill-govern v4：固化开发目录与安装边界
- feipi-techreport-ppt-skill v3：归位基准场景与回归产物
- feipi-plantuml-generate-diagram v9：分离图包测试与运行资源
- feipi-dingtalk-send-webhook v5：分离离线测试与运行资源
- feipi-video-read-url v6：分离回归测试与运行资源

## 2026-09-13
- feipi-video-read-url v5：统一版本筛选，修复文本截断与终态诊断

## 2026-09-10
- feipi-plantuml-generate-diagram v8：完善权限与预检回执，注释随需求批量排版

## 2026-09-09
- feipi-plantuml-generate-diagram v7：思维导图默认向右，统一执行与修复同文件校验

## 2026-09-08
- feipi-video-read-url v3：保留失败原因与依赖版本诊断

## 2026-09-05
- feipi-plantuml-generate-diagram v6：修复活动分支、真实渲染与缺陷升级

## 2026-09-04
- feipi-techreport-ppt-skill v2：固化令牌、合同与真实验收

## 2026-08-30
- feipi-plantuml-generate-diagram v5：合并入口、限时预检与一次启动
- feipi-patent-generate-innovation-disclosure v9：前置预检并绑定一次启动
- feipi-skill-govern v3：更新统一作图命名示例

## 2026-08-26
- feipi-patent-generate-innovation-disclosure v8：固化阶段检查点、有界并行与渐进式上下文加载

## 2026-08-25
- feipi-patent-generate-innovation-disclosure v6：分阶段交付、关键上报、观测与图包复用
- feipi-plantuml-generate-diagram v4：校准复用耗时、renderer 调用计数与 SVG 错误识别

## 2026-08-24
- feipi-patent-generate-innovation-disclosure v5：分级编排与全链路耗时观测
- feipi-plantuml-generate-diagram v3：单次渲染与未变图包复用

## 2026-08-09
- feipi-patent-generate-innovation-disclosure v4：补强确认、竞品、内外稿与目录隔离
- feipi-plantuml-generate-diagram v2：补齐图型与编号契约

## 2026-08-07
- feipi-video-read-url v2：修正沙箱网络误判与代理提示

## 2026-05-12
- `feipi-plantuml-generate-diagram` v1：新增 PlantUML 通用作图统一入口；支持 fallback 模式、类型路由、架构图/时序图 typed profile；保留旧 skill 作为兼容入口。

## 2026-04-06
- `feipi-skill-govern` v2：升级命名真源、收口安装包装器并移除临时治理产物。
- `feipi-video-read-url` v1：合并视频链路并内聚脚本。
- `feipi-patent-generate-innovation-disclosure` v3：切换 v2 命名并补本地校验。
- `feipi-plantuml-generate-architecture-diagram` v4：切换 v2 命名并补本地校验。
- `feipi-plantuml-generate-sequence-diagram` v5：切换 v2 命名并补本地校验。
- `feipi-dingtalk-send-webhook` v4：切换 v2 命名并补本地闭环。
- Step 2B：`feipi-automate-dingtalk-webhook` → `skills/integration/feipi-web-dingtalk-webhook/`，action 从 `automate` 改为 `web`。

## 2026-04-03
- `feipi-gen-plantuml-sequence-diagram` v2：补齐渲染覆盖与模板一致性。
- `feipi-gen-plantuml-arch-diagram` v1：模板驱动并补前后置校验。

## 2026-04-02
- `feipi-gen-skills` v4：收敛脚手架并补强效果校验。

## 2026-03-22
- `feipi-gen-plantuml-code` v3：本地优先并切换新端口变量。
- `feipi-gen-skills` v3：收紧边界并抽象命名规则。

## 2026-03-21
- `feipi-summarize-video-url` v4：拆分摘要背景触发并补单问模式。

## 2026-03-17
- `feipi-automate-dingtalk-webhook` v3：收紧语法并补真机烟测。
- `feipi-read-youtube-video` v3：缩短样本并补快档烟测。
- `feipi-read-bilibili-video` v3：缩短样本并补快档烟测。
- `feipi-summarize-video-url` v3：缩短样本并统一时长标注。
- 仓库级脚本：补字幕择优与 Metal 回退。

## 2026-03-16
- `feipi-gen-skills` v2：统一同日版本规则并补齐自测。
- `feipi-gen-innovation-disclosure` v2：重构交底书流程与验收规则。
- `feipi-automate-dingtalk-webhook` v2：补齐文本脚本与离线自测。
- `feipi-gen-plantuml-code` v2：补强触发流程与失败修复。
- `feipi-ops-openclaw-config` v2：补强确认流程与失败修复。
- `feipi-read-bilibili-video` v2：补强默认策略与失败处理。
- `feipi-read-youtube-video` v2：补强回退链路与默认策略。
- `feipi-summarize-video-url` v2：补强选档与交付边界。

## 2026-03-01
- 安装脚本支持 `AGENT=qwen`。
- 完善 `feipi-gen-skills` 变更记录要求并更新 README 安装说明。
- `feipi-gen-skills` 文档结构重构，规则下沉到 `references/`。
- `feipi-gen-skills` 目录标准合并结构与说明。
- 优化 `feipi-summarize-video-url`：背景分析改为视频关键词驱动、交付节奏改为同轮连续输出、转写产物去空格并更新路径表述与校验规则。
- 优化 `feipi-summarize-video-url`：第二次交付强制使用视频外背景资料并附来源清单（含新闻原文/原始文件），同步更新背景请求包与测试校验。
- 优化 `feipi-summarize-video-url`：YouTube 认证失败时自动无 Cookie 重试，新增 noauth 日志提示。
- 优化 `feipi-read-youtube-video`：检测到本地代理端口时优先使用代理下载，失败回退直连。
- 优化 `feipi-summarize-video-url`：新增转写执行严格性约束，禁止自动下载或切换 whisper 模型。
- 优化 `feipi-summarize-video-url`：禁止手写 whisper-cli 参数并提示 `-ot` 误用会触发 `stoi` 错误。
- 优化 `feipi-read-bilibili-video`：默认直连，直连失败且代理端口可用时才使用代理。
- 优化 `feipi-summarize-video-url`：强制经 `extract_video_text.sh` 取转写并校验四个产物非空，避免直接调用依赖脚本。
- 修复 `feipi-summarize-video-url`：无 Cookie 重试时避免 `cmd_prefix` 未定义导致脚本失败。
- `feipi-gen-skills`：变更记录规则极简化。
