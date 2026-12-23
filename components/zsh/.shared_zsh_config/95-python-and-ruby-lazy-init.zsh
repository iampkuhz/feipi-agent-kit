# 仅在调用管理命令时加载 Shell 函数，普通解释器不执行 init，也不写 rehash 缓存。
if (( ${+commands[pyenv]} && ! ${+functions[pyenv]} )); then
  pyenv() {
    unfunction pyenv
    local init
    init="$(command pyenv init - --no-rehash zsh)" || return
    eval "$init" || return
    pyenv "$@"
  }
fi
if (( ${+commands[rbenv]} && ! ${+functions[rbenv]} )); then
  rbenv() {
    unfunction rbenv
    local init
    init="$(command rbenv init - --no-rehash zsh)" || return
    eval "$init" || return
    rbenv "$@"
  }
fi
