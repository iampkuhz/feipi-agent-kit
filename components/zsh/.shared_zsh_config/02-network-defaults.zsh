# 尊重空值和调用方的小写配置，兼容只读小写代理例外列表的客户端。
if [[ $OSTYPE == darwin* ]]; then
  export NO_PROXY="${NO_PROXY-${no_proxy-127.0.0.1,localhost,192.168.0.0/16}}"
fi
if (( ${+NO_PROXY} )); then
  export no_proxy="${no_proxy-$NO_PROXY}"
fi
