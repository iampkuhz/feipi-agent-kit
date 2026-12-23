# 当前版本链接随 sdk default 更新。sdk use 和调用方显式指定的版本优先。
() {
  local name tool variable dir
  local root="${SDKMAN_CANDIDATES_DIR:-${SDKMAN_DIR:-$HOME/.sdkman}/candidates}"
  for name in java maven gradle kotlin; do
    case $name in
      java) tool=java; variable=JAVA_HOME ;;
      maven) tool=mvn; variable=MAVEN_HOME ;;
      gradle) tool=gradle; variable=GRADLE_HOME ;;
      kotlin) tool=kotlinc; variable=KOTLIN_HOME ;;
    esac
    dir=${(P)variable:-}
    if [[ -n $dir && -x "$dir/bin/$tool" ]]; then
      _feipi_selected+=("$dir/bin")
    elif [[ -z $dir && -x "$root/$name/current/bin/$tool" ]]; then
      dir="$root/$name/current"
      typeset -gx "$variable=$dir"
      _feipi_selected+=("$dir/bin")
    fi
  done
}
