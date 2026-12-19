# 版本目录归用户管理，工作台更新时保留已装版本和默认选择。
export PYENV_ROOT="${PYENV_ROOT:-$HOME/.pyenv}"
if [[ -x "$PYENV_ROOT/bin/pyenv" ]]; then
  path=("$PYENV_ROOT/bin" $path)
fi
if (( $+commands[pyenv] )); then
  eval "$(command pyenv init - --no-rehash zsh)"
fi

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
if [[ -s "$NVM_DIR/nvm.sh" ]]; then
  source "$NVM_DIR/nvm.sh"
fi

export SDKMAN_DIR="${SDKMAN_DIR:-$HOME/.sdkman}"
if [[ -s "$SDKMAN_DIR/bin/sdkman-init.sh" ]]; then
  source "$SDKMAN_DIR/bin/sdkman-init.sh"
fi
