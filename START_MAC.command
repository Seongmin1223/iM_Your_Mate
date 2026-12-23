#!/bin/sh
set -u
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)" || exit 1

PY_CMD=""
for candidate in python3 python /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
            PY_CMD="$candidate"
            break
        fi
    fi
done

if [ -z "$PY_CMD" ]; then
    echo "[오류] Python 3.10 이상을 찾을 수 없습니다."
    echo "https://www.python.org/downloads/ 또는 'brew install python' 으로 설치한 뒤 다시 실행해 주세요."
    printf "창을 닫으려면 Enter를 누르세요..."
    read -r _
    exit 1
fi

"$PY_CMD" "scripts/bootstrap.py" "$@"
EXIT_CODE=$?

if [ "$EXIT_CODE" -ne 0 ]; then
    echo ""
    echo "[안내] 실행 중 오류가 발생했습니다. 위 메시지를 확인해 주세요."
    printf "창을 닫으려면 Enter를 누르세요..."
    read -r _
fi
exit "$EXIT_CODE"
