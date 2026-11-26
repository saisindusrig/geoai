#!/usr/bin/env bash
set -euo pipefail
test "$(uname -s)" = Linux
test -x /bin/bash
dir=$(cd -- "$(dirname -- "$0")" && pwd -P)
while IFS= read -r -d '' script; do
  /bin/bash -n -- "$script"
done < <(find "$dir" -type f -name '*.sh' -print0)
printf 'LINUX_BASH_SYNTAX_PASS\n'
