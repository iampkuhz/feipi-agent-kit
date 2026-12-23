# 在决定工具位置之前应用本机选项，服务原有变量只按用途读取。
source "${${(%):-%N}:A:h}/read-settings.zsh" shared
