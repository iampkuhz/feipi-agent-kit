# 百度网盘找文件的维护与验收

`../SKILL.md` 负责意图、授权和交付。宿主从 `../agents/openai.yaml` 发现入口。`../scripts/pan.py` 分派命令，`drive.py` 适配百度返回的列表、分页和业务错误，`tasks.py` 在用户私有状态目录的 `feipi-baidupan` 下按独立任务号保存转存回执，按账号与选择号索引最近一次任务。回执保存文件元数据和账号指纹，供跨会话恢复。删除回执不明时，复查文件是否存在及归属再继续。没有通用删除或批量同步入口。

Kit 根的 `scripts/workbench/local_cli.py` 声明依赖，`scripts/workbench/bdpan.py` 维护版本下限与安装器。授权参数与[百度官方登录脚本](https://github.com/baidu-netdisk/bdpan-storage/blob/main/skills/baidu-drive/scripts/login.sh) v1.7.8 对齐。更新时核对安全确认、浏览器授权、领取、身份检查和分页字段，禁止保存真实凭证或用户清单。

从本目录运行 `bash ../tests/run.sh` 验证合成样本。Kit 根运行 `python3 -m unittest discover -s tests/workbench -p test_local_cli.py` 和 `python3 scripts/harness/validate_skill_layout.py`。在 macOS 和 Linux 隔离 HOME 验证默认、点名、分组安装与再次默认安装。用安装副本和 `../evals/cases.json` 的正常请求与相邻失败请求核对真实 Agent 产物。

经授权的账号回归应先检索已知的大小写不同的文件以及相邻集数和字幕，再查分享的根层、多页和下级目录。仅选许可范围内的一个小文件，核对副本和下载摘要。用户要求清理时，分别复查本地、应用目录、新建目录与文件。服务端总数和分享内容可能变化，记录当次实测范围。
