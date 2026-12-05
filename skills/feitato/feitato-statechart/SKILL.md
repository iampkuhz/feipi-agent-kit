---
name: feitato-statechart
description: 用 TLC 检查产品流程、协议或服务的 TLA+ 状态模型，输出 Mermaid 状态图及违反规则的最短路径。适合按状态复核设计或还原故障路径，需显式启用。
disable-model-invocation: true
install-scope: project
icon: shield
color: purple
---

# 用 Statechart 检查状态模型

用读者能辨认的状态和动作表达系统行为，由有权判断的人确认规则和结果。

## 准备与运行

在仓库外的临时工作目录写 TLA+ 规格和配置。先把 `skill_root` 设为已加载 Skill 的绝对路径。

默认先复用本机已验证的依赖。将 `TLA2TOOLS` 设为可读 TLC JAR 的绝对路径，确认 `JAVA` 或 PATH 中的 `java` 是可运行的 Java 11 及以上。任一依赖无法确认时，在启动命令前报告缺项。启动器找不到预置 TLC 时会调用 mise，必要时自动下载 Java 和 TLC。只有确认安装及联网权限都已授权，才允许运行这一分支。

从临时模型目录在 POSIX 环境运行：

```sh
if [ ! -f "${TLA2TOOLS:-}" ] || [ ! -r "$TLA2TOOLS" ]; then
  echo '缺少已验证的本地 TLC JAR，请先设置 TLA2TOOLS。' >&2
  exit 2
fi
JAVA=${JAVA:-java}
if ! "$JAVA" -version; then
  echo 'Java 不可运行，请先设置 JAVA。' >&2
  exit 2
fi
export TLA2TOOLS JAVA
"$skill_root/scripts/statechart" SPEC.tla --out model-chart
```

POSIX 启动器从可用的 Node、Bun 或 Deno 选择运行时。原生 Windows 使用 Node 22.18 至 22.x 或 23.6 及以上。将 `$model_dir` 设为临时模型目录。按同一前置要求用 `Test-Path -LiteralPath $env:TLA2TOOLS -PathType Leaf` 检查 JAR，确认 `$env:JAVA` 或 PATH 中的 `java` 通过 `-version` 检查。先从已加载的 Skill 根解析脚本绝对路径，再进模型目录：

```powershell
$entry = (Resolve-Path -LiteralPath (Join-Path $skill_root 'scripts/statechart.ts')).Path
Set-Location -LiteralPath $model_dir
node --disable-warning=ExperimentalWarning $entry SPEC.tla --out model-chart
```

两个入口都支持 `--config FILE`、`--view FILE` 和 `--out DIR`。命令中的输出目录必须是新目录或空目录；也可省略，由命令使用模型旁的默认目录。

## 定义规则和状态

- 把读者认可的每条规则写成 `INVARIANT`。模型缺少表达规则所需的值时补上变量。给 `Next` 的动作分别命名，确保 Trace 能辨认每一步。
- 没有后续动作的状态会违反 `NoDeadlock`，正常结束状态也一样。已有同名 `INVARIANT` 或 `PROPERTY` 时，对应规则名显示为 `CHECK_DEADLOCK`。在 `Next` 中加入只对终态为真且不改变模型的动作，例如仅在支付完成或支付失败时允许原地结束，并在 `step()` 中命名。
- 将模型和条件限定到可检查的范围。TLC 会在发现违规后继续，模型无界时可能一直运行。

## 选择视图

需要自定义图和报告时，用 `--view` 传入视图模块。模块中的状态名、箭头和条件面向读者，函数只依赖入参。TLC 序列在 `vars` 中用从 1 开始的键表示，集合用数组表示。

- `state(vars)` 返回字符串画平面图，返回数组画父子状态，返回对象时每个键画一个并行区域。状态名用读者看到或关心的现象，避免变量名。TLC 的一步如果没有改变标签，图不画该步。读者需要看到动作时细分标签。
- 可提供 `step(action, from, to)`。标签写读者能辨认的动作，同一结果合并为同一箭头。仅在特定条件成立时，把条件写在标签末尾的方括号中。并行区域的跨区域条件由工具生成；手写条件会取代它，并可能合并本该分开的箭头。决定分流的值未在任何标签中显露时，把可观察结果写进箭头。
- 可提供 `group(vars)`、`colors` 和 `title` 确定阶段、颜色和标题。合并后的一个展示状态若包含不同阶段便不加阶段色。命令对每个模型状态最多求值一次 `state` 和 `group`，对每条转移最多求值一次 `step`。
- 图以约二十条箭头为参考。先合并行为相同的状态标签，保留故障路径及标记。两种不同违规不能合并到同一状态。只能将一整条箭头的多条底层动作都隐藏或都保留，确保所有展示状态从起点可达，有后续动作的状态至少保留一条出边。交接时列出隐藏了哪些动作。

## 读取与交付

- `breaks` 表示该展示状态后的模型状态均破坏相应规则。`mayBreak` 表示其中一部分模型状态破坏规则。并行图中的标记要求所涉各区域的所有状态组合都违反同一规则。结合图例注明每条规则及实际出错状态。
- 配置中的 `VIEW` 或 `SYMMETRY` 会令 TLC 合并等价状态，图可能指向该等价类的代表。对于 `CONSTRAINT` 或 `ACTION_CONSTRAINT` 筛掉的状态或动作，TLC 仍可能在边界核对规则，图和报告应保留最短违规路径。边界之外不展开，未探索死锁也不展示。
- 命令以单 worker 按配置运行 TLC。发生违规时删去该规则并重跑。首次违例后的每轮最多检查 100,000 个独立状态。遇到上限或错误，从报告的 `Rules not checked` 标出未核规则，并与已通过区分。上限会改变变量顺序，可能得到不同的 `PROPERTY` 反例。
- `tlc.out` 保存原配置运行的输出。图未包含某条故障路线时，从 `tlc-RULE.out` 回查该规则的 Trace。重复的 JVM 首条建议警告在捕获输出中合并。
- 交付 `chart.mmd` 的 Mermaid 文本和报告。以原配置统计，超过 500 个状态时仅画违规路径。超过上限且无违规时不生成图，报告仍给出状态数和规则结果。需要完整图时缩小模型。需要图片或图难以用文字阅读时，按 `references/render.md` 用固定 Pele 渲染；只有用户要求时才换渲染器。
- 把图及 Mermaid 文本交给负责判断的人。逐条给出规则、读者能理解的表述及报告中的路径编号，说明模型省略的内容，提供更换 `--out` 后可重跑的命令。描述真实代码时，逐动作在实际代码验证每条故障路径。若故障不复现，继续核对模型与代码的差异。
