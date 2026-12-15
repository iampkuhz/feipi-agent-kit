只使用分配给本项目的独立 Git 副本。核对项目标识、实际路径和显式主干。不要切换到日常资料库或其他项目目录。项目本地数据、可重建缓存和本轮临时目录分别使用 FEIPI_DATA_DIR、FEIPI_CACHE_DIR 和 FEIPI_TMP_ROOT。每次用 mktemp -d 新建临时目录，仅清理本轮产生的文件。涉及共享 Agent、Skill、Workflow 的变更交由运维项目处理。
