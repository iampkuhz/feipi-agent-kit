# 百度网盘找文件的维护与验收

`../SKILL.md` 负责意图、授权和交付。宿主从 `../agents/openai.yaml` 发现入口。`../scripts/pan.py` 分派命令，`drive.py` 适配百度返回的列表、分页和业务错误，`tasks.py` 在用户私有状态目录的 `feipi-baidupan` 下按独立任务号保存转存回执，按账号与选择号索引最近一次任务。回执保存文件元数据和账号指纹，供跨会话恢复。删除回执不明时，复查文件是否存在及归属再继续。没有通用删除或批量同步入口。

Kit 根的 `scripts/workbench/local_cli.py` 声明依赖，`scripts/workbench/bdpan.py` 维护版本下限与安装器。授权参数与[百度官方登录脚本](https://github.com/baidu-netdisk/bdpan-storage/blob/main/skills/baidu-drive/scripts/login.sh) v1.7.8 对齐。更新时核对安全确认、浏览器授权、领取、身份检查和分页字段，禁止保存真实凭证或用户清单。

从本目录运行 `bash ../tests/run.sh` 验证合成样本。Kit 根运行 `python3 -m unittest discover -s tests/workbench -p test_local_cli.py` 和 `python3 scripts/harness/validate_skill_layout.py`。在 macOS 和 Linux 隔离 HOME 验证默认、点名、分组安装与再次默认安装。用安装副本和 `../evals/cases.json` 的正常请求与相邻失败请求核对真实 Agent 产物。

经授权的账号回归应先检索已知的大小写不同的文件以及相邻集数和字幕，再查分享的根层、多页和下级目录。仅选许可范围内的一个小文件，核对副本和下载摘要。用户要求清理时，分别复查本地、应用目录、新建目录与文件。服务端总数和分享内容可能变化，记录当次实测范围。

## 可选目录依赖

目录整理和检索共用一个 Skill 和 `scripts/pan.py`。仅整理功能需要额外的第三方命令，工作台默认不安装它们。使用受信环境，检查 `bdp --version`、`BaiduPCS-Go --version`、`node --version`。按[上游源码](https://github.com/NkAntony777/baiduwangpan-cli/tree/1af38e5073ddcd2c8097c36fbef28911a38af1a3)安装 bdp 1.16.1 和锁定的依赖，使用 Node.js 24、Chrome 或 Edge、[BaiduPCS-Go v4.0.2](https://github.com/qjfoidnh/BaiduPCS-Go/releases/tag/v4.0.2)。核对发布摘要。把同一引擎放在 PATH 和 bdp 包根，使用两者的默认账号。安装第三方 Skill、读取配置文件、复制会话或将登录凭据交给 Agent 均无必要。

`scripts/folders.py` 用引擎的 who 和 meta 核对账号和目录标识。扫码会话下 ls 可能报 -6。改用 bdp 自带的 du 和 organize 预览交叉检查，依赖独立的浏览器会话。只取计划中的原路径及大小，不执行自动分类。最多扫描八层、五万条文件，深度或条数截断、零字节文件被忽略造成计数差异时拒绝执行。写操作调用 mkdir 或 mv，前后逐项复核。预览号绑定账号、路径、标识和清单，不承担鉴权。路径操作和查询之间没有原子性，暂停并发修改。

隔离回归覆盖模拟的未登录、引擎同步失败、目录冲突、清单不一致和写入回读。经授权的宿主验收只用唯一命名的临时空目录，核对移入、改名、恢复及测试数据回收。不要提交真实账号或目录清单。
