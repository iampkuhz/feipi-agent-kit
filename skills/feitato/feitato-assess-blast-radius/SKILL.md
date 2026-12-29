---
name: feitato-assess-blast-radius
description: 发版前从源码和调用关系查改动会波及哪些间接消费者，并实跑证明放行所依赖的一两条事实。
disable-model-invocation: true
install-scope: project
icon: search
color: yellow
---

# 核改动影响范围

1. 在授权内取得 PR 及其提交，从 diff 和变更符号确认行为差异。定位最能排除真实风险的一两条安全事实。
2. 沿版本锁定的依赖源码及补丁追调用、调度和清理时序。继续追搜索符号够不到的接口数据、存储、线格式、跨语言读取、feature flag 或间接调用。只列能定位的风险，每条给真实 `file:line`、发生条件、可能性、代价及核查方法；另列已核消解项及可查的源码位置。
3. 对每条关键事实尽量取得更强证据：推断 → `file:line` → 逐步排除失败路径 → 调实物函数的脚本或测试 → 运行产品。实物可运行时，用脚本或测试实际调用，交确切命令和输出。不能运行时标未证实并写停在哪一级。使用本地隔离及经授权的操作面。
4. 大范围改动需要多路独立取证时，由具备授权和入口的协调角色用 `$feitato-compare-candidates` 组织。当前只读角色先交已查证部分、未覆盖调用及仍需检查的条件。回复说明变化、放行事实及证据、真实风险、已排除项、合入前最便宜的检查及所写脚本。对外前去除私有信息。获准且入口可用时，可用 `$feipi-writing-compose-text` 只校订，或仅读取项目套件 `$feitato-review-technical-docs` 根的 `line-editing/guide.md`。
