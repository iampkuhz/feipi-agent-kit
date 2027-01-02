# 在另一台 Mac 接单

新的普通项目使用 [Feitato 双端](feitato-trial/README.md)。完成下方设备登录和 Kit 更新后，在目标机运行 `./workbench multica plan --feitato` 和 `./workbench multica apply --feitato`。新项目选择 General，工程四席继续使用原路由。只给原有独立试跑环境维护旧设备身份时才需要后面的设备试跑命令。

已有工作区须已发布 [General](../runtime/config/workflows/general.json)、所选标准角色、对应的工作区 Skill 和可选的[工程流程](../runtime/config/workflows/engineering.json)。新设备使用 Python 3.11 及以上版本，安装并登录 Codex，独立连接官方 Cloud。无需复制凭据、旧 daemon 身份或项目目录。

## 登录和更新

先用 [Multica CLI](https://multica.ai/docs/cli) 核对已有连接。第一次安装运行下列前两行。若桌面端已提供在线 Runtime，跳过安装和重复启动，确认 CLI 所在工作区与设备一致。

```sh
brew install multica-ai/tap/multica
multica setup
multica runtime list
```

首次用 `git clone https://github.com/iampkuhz/feipi-agent-kit.git` 取得 Kit。进入干净的 main 分支，以后更新先拉取主干。

```sh
cd feipi-agent-kit
git pull --ff-only origin main
./workbench multica plan --feitato
./workbench multica apply --feitato
```

## 维护旧设备试跑身份

```sh
python3 -IB components/multica/maintenance/operate.py device
```

按提示选择是否同时安装工程四席。预览列出目标设备和动作，确认写入时输入 `y`，回车取消。当前 daemon 的在线 Codex Runtime 已绑定全部标准角色时直接复用。绑定不完整、内容漂移或设备身份冲突时停下，核对输出中的对象再重试。

### 核对旧试跑环境

1. 在 Cloud 创建独立项目，选择 **General**，将负责人设成命令输出的 **General Task Executor · 设备标记**。试跑无需项目资源。旧项目继续使用原负责人。
2. 新建一张卡，写入「仅根据以下合成材料整理纪要，交付到本卡，无需发消息或读写外部文件。会议 M-42 决定采用蓝色封面，林甲周五前交稿，下次会议时间待定。」放入 **Todo**，不要再手动启动。
3. 由平台派给项目负责人。在卡片的 Runs 查看执行身份及设备，核对原卡经过 In Progress、In Review 到 Done，纪要包含决定、负责人、期限与未定事项。重复提交同一会议时先按会议标识查原卡。
4. 工程任务另建项目，按任务授权配置新机能访问的代码资源，选择 **工程审查与交付 · 设备标记**。Todo 交 Analyst，范围明确后 In Progress 交 Implementer，候选可取回后 In Review 交 Verifier，独立验收通过才进 Delivery 交 Coordinator。核实约定交付后才进 Done。范围需重定退 Todo，验证失败退 In Progress，候选变化退 In Review。

缺关键外部条件时，当前席在原卡写明缺项、恢复阶段、负责人及唯一接收入口，再进 Blocked。按[唤醒策略](../../../skills/collaboration/feipi-multica-operations/assets/wakeup-policies.json)使用原线程回复、原生依赖或一次性检查。原席核实证据后恢复先前阶段。已有唤醒留在原卡。设备命令不复制定时任务，受管项目巡检会跳过独立试跑。

每个设备角色独立、私有、并发上限为 1。新工程路由从同一 JSON 生成，仅替换四席绑定。命令不改工作区 Skill、全局状态、原角色或项目关联。停用时先检查该设备的在途 Run 和唤醒，移除试跑项目对专用流程和角色的引用后再归档专用角色。保留共享 General。
