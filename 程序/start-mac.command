#!/bin/bash
cd "$(dirname "$0")" || exit 1

# Reuse an existing compatible runtime; startup never downloads dependencies.
task_python=""
for task_candidate in \
  "$PWD/.venv/bin/python" \
  "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3" \
  "$(command -v python3 2>/dev/null)"; do
  if [ -n "$task_candidate" ] && [ -x "$task_candidate" ] && \
     "$task_candidate" -c 'import sys, reportlab, openpyxl; assert sys.version_info >= (3, 12)' 2>/dev/null; then
    task_python="$task_candidate"
    break
  fi
done

if [ -z "$task_python" ]; then
  echo '未找到可用的 Python 3.12 或更新版本及软件依赖。请按 README 使用说明配置后再启动。'
  read -r -p '按回车退出'
  exit 1
fi

"$task_python" launcher.py "$@"
task_result=$?
if [ "$task_result" -ne 0 ]; then
  read -r -p '按回车退出'
fi
exit "$task_result"
