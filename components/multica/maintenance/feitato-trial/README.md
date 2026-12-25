# 在另一台机器试用 Feitato 直派

用一个私有 Agent 接手一张卡。它按需创建 Codex 原生子代理，收回结果并自己更新原卡。使用工作区已有的 Default，不新增 Workflow，不给 Todo 绑定处理人。现有 Engineering 项目继续由四席接力。

## 在新机器上准备

1. 在目标机器安装 Python 3.11 以上版本，独立登录 Multica 和 Codex。可参考[设备登录](../device.md#登录和更新)，只做登录和 Runtime 检查。桌面端已有在线本地 Codex Runtime 时复用它，不重复启动 daemon，也不用执行四席装配。试用以 Multica CLI 0.17.0 为准。
2. 确认该 Runtime 支持本地隔离工作树、[模板](agent.json)指定的模型和推理档位，以及 Codex 原生子代理。模型用 Agent 字段指定。仅该 Agent 的 `custom_args` 启用子代理并沿用系统代理，保持 daemon 全局配置。并发上限 3 指同时接单的 Run 数，子代理数量服从业务仓规。
3. 在拉取主干后的 Kit 根目录运行下面的只读预览。示例用一个新的显示名，避免与原机的 Feitato 撞名。省略名字时核对默认名 `Feitato`。

```sh
python3 -IB components/multica/maintenance/feitato-trial/preview.py "Feitato Trial"
```

按提示选择工作区和本机 Runtime。预览不会执行写入，也不会派工。只在自己的管理终端查看输出，命令包含当前工作区、Runtime 和 Skill 的标识。

| 预览结果 | 操作 |
| --- | --- |
| 退出 2，显示 `agent create` | 核对工作区、本机 Runtime、私有权限和[指令](instructions.md)。需要创建时复制执行整条命令，再用同一个名字预览。 |
| 退出 2，显示 `agent skills add` | 核对 Agent ID 与刚创建的回执相同，再执行补挂命令并重新预览。回执不明时先查回，避免重复创建。 |
| 退出 1 | 按提示核对缺项。同名对象绑定不同 Runtime 或配置不一致时另取试用名，保留旧对象。 |
| 退出 0 | 已核对 Agent、[50 个工作区 Skill](skills.toml) 的挂载和 Default 处理人。仍需核对业务项目、Skill 内容版本及实际运行。 |

优先复用已试跑的工作区。本机 Skill 继承机制保持开启。若工作区从未试用，常规发布清单可能缺少 `feitato-compare-candidates`、`feitato-coordinate-parallel-work`、`feitato-recap-session`、`feitato-review-code-comments`、`feitato-review-instructions`、`feitato-run-complex-workflow`。从同一 Kit 版本的 [Feitato 源码](../../../../skills/feitato/) 按同名目录核对，由工作区管理员按授权补齐缺项。不要覆盖同名包。预览按名称唯一匹配并核对挂载 ID，不核验包内字节。模板位于受管配置目录之外，`workbench multica apply` 不会替你安装这个试用角色。

## 用一张只读卡验收

另建试用项目，选择 Default。按数据边界设置项目可见性，工作区可见时其他成员也可能读到任务内容。使用新机器的 daemon 和业务仓库本地路径，选择隔离工作树模式。保留原项目、原机资源与历史任务。项目可见性与 Agent 的私有调用权限分别生效。

直接把一张 Todo 卡指派给预览通过的 Agent。确认仓库允许只读子代理和本次模型调用后，可使用下面的正文。

> 在当前隔离工作树上只读核对仓库文档。请创建一个独立的 Codex 原生子代理，由它找出一个已有验证命令及出处。子代理不得再派工、改文件或操作工单。主会话收回结果后对照原文核实，回执写明基线、子代理返回的命令、出处和复核结果。无需实际运行该命令。回读回执后完成原卡。无法创建或收回子代理时说明阻断，不以主会话自查替代。

核对原卡由同一负责人从 Todo 进入 In Progress，再到 Done。对照本次运行事件确认创建、回收和复核，没有 Coordinator 接手、额外工单或未结束的子代理。只有 Done 不能证明子代理已执行。阻断时在原卡保留恢复点。改代码时另写交付停点、候选保存方式和独立验收要求，临时工作树可能随 Run 回收。

停止试用时先停止新指派，核对没有在途 Run 或待办，再按归属归档试用 Agent 和试用项目。不要删除共享 Skill、修改 Default 或停用共用 daemon。
