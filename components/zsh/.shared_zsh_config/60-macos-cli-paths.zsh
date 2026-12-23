# 用户独立安装的 CLI 不改变系统工具链。
if [[ $OSTYPE == darwin* ]]; then
  _feipi_add_bins "$HOME/.local/share/solana/install/active_release/bin" "$HOME/.lmstudio/bin" "$HOME/.utoo-proxy"
fi
