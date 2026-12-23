[[ $OSTYPE == darwin* ]] || return 0
# 无界面 LibreOffice 使用的内置 Fontconfig 默认找不到本机中文字体。
# 复用 Homebrew 的标准配置，保留用户在私有 env 中明确选择的其他配置。
if [[ -z "${FONTCONFIG_FILE:-}" ]]; then
  for fontconfig_file in /opt/homebrew/etc/fonts/fonts.conf /usr/local/etc/fonts/fonts.conf; do
    if [[ -r "$fontconfig_file" ]]; then
      export FONTCONFIG_FILE="$fontconfig_file"
      break
    fi
  done
  unset fontconfig_file
fi
