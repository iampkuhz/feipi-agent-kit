# 基础路径直接探测安装目录。Node 由 nvm 优先选择，Homebrew Node 仅作回退。
if [[ $OSTYPE == darwin* ]]; then
  for _feipi_dir in /opt/homebrew /usr/local; do
    [[ -x "$_feipi_dir/bin/brew" ]] || continue
    _feipi_add_bins "$_feipi_dir/opt/libpq/bin" "$_feipi_dir/opt/postgresql@18/bin" \
      "$_feipi_dir/opt/perl/bin" "$_feipi_dir/bin" "$_feipi_dir/sbin"
    [[ ! -d "$_feipi_dir/opt/node/bin" ]] || path+=("$_feipi_dir/opt/node/bin")
  done
fi
