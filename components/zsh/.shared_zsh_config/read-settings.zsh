# 环境文件按赋值数据读取。禁止执行私有脚本、命令替换或间接展开任意变量。
() {
  emulate -L zsh
  setopt extendedglob
  local scope=$1 file line key value quote
  local assignment='^[[:blank:]]*(export[[:blank:]]+)?([A-Z_][A-Z_0-9]*)=(.*)$'
  local -a match mbegin mend
  local MATCH MBEGIN MEND
  for file in "$HOME/.env.$scope" "$HOME/.env"; do
    [[ -f $file && -r $file ]] || continue
    while IFS= read -r line || [[ -n $line ]]; do
      [[ $line =~ $assignment ]] || continue
      key=$match[2]
      # 保护调用方显式给出的值（包括空串），以及 Shell 的启动状态。
      [[ $key != (HOME|PATH|ZDOTDIR|IFS|BASH_ENV|ENV) ]] || continue
      (( ${+parameters[$key]} )) && continue
      if [[ $file == "$HOME/.env" ]]; then
        case "$scope:$key" in
          shared:(CODEX_HOME|OPENCLAW_HOME|AGENT_DRAWIO_BUILD_PROXY)) ;;
          shared:(HTTPS_PROXY|HTTP_PROXY|ALL_PROXY|NO_PROXY|LITELLM_BASE_URL|AGENT_CHROME_PROFILE|AGENT_VIDEO_PROXY_PORT|AGENT_DRAWIO_SERVER_PORT|AGENT_PLANTUML_SERVER_PORT|AGENT_YOUTUBE_COOKIE_FILE|AGENT_BILIBILI_COOKIE_FILE)) ;;
          shared:(NVM_DIR|PYENV_ROOT|RBENV_ROOT|SDKMAN_DIR|CARGO_HOME|GOPATH|GOBIN|JAVA_HOME|GRADLE_HOME|MAVEN_HOME|FONTCONFIG_FILE)) ;;
          shared:LITELLM_LOCAL_API_KEY)
            [[ -n ${CODEX_THREAD_ID:-} || -n ${CLAUDECODE:-} || -o interactive ]] || continue ;;
          interactive:(EDITOR|VISUAL|AUTOCOMPLETE_API_BASE|AUTOCOMPLETE_API_KEY|AUTOCOMPLETE_MODEL|GRAMMARLY_NODE_PATH)) ;;
          *) continue ;;
        esac
      fi
      value=${match[3]%$'\r'}
      value=${value%%[[:blank:]]#}
      quote=$value[1]
      if [[ $quote == '"' || $quote == "'" ]]; then
        [[ ${#value} -ge 2 && $value[-1] == $quote ]] || continue
        value=$value[2,-2]
        [[ $value != *"$quote"* ]] || continue
      else
        value=${value%%[[:blank:]]##\#*}
        [[ $value != *[[:blank:]]* ]] || continue
      fi
      if [[ $quote != "'" ]]; then
        case $value in
          '$HOME/'*|'${HOME}/'*) value="$HOME/${value#*/}" ;;
          '$LITELLM_BASE_URL'|'${LITELLM_BASE_URL}')
            [[ $key == AUTOCOMPLETE_API_BASE && -n ${LITELLM_BASE_URL:-} ]] || continue
            value=$LITELLM_BASE_URL ;;
          '$LITELLM_LOCAL_API_KEY'|'${LITELLM_LOCAL_API_KEY}')
            [[ $key == AUTOCOMPLETE_API_KEY && -n ${LITELLM_LOCAL_API_KEY:-} ]] || continue
            value=$LITELLM_LOCAL_API_KEY ;;
          *'$'*|*'`'*) continue ;;
        esac
      fi
      typeset -gx -- "$key=$value"
    done < "$file"
  done
} "$1"
