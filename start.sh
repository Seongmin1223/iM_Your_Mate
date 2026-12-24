#!/bin/sh
set -u
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)" || exit 1

PY_CMD=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
            PY_CMD="$candidate"
            break
        fi
    fi
done

if [ -z "$PY_CMD" ]; then
    echo "[오류] Python 3.10 이상을 찾을 수 없습니다."
    echo "https://www.python.org/downloads/ 또는 패키지 매니저로 Python 3.10+ 를 설치해 주세요."
    exit 1
fi

exec "$PY_CMD" "scripts/bootstrap.py" "$@"
