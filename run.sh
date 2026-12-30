#!/bin/bash
# launchd 가 부르는 자동 실행. 실행용 폴더(~/Library/Application Support/trend-line) 안에서 돈다.
#  1. 추세선을 다시 계산한다. 새로 끝난 거래일이 없으면 아무것도 바꾸지 않는다.
#  2. 바뀌었으면 맥 알림을 띄우고 GitHub 에 올린다 (저장소가 연결돼 있을 때만).
export PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export LANG=ko_KR.UTF-8 GIT_TERMINAL_PROMPT=0
cd "$(dirname "$0")" || exit 1
echo "== $(date '+%Y-%m-%d %H:%M:%S')"

# 맥이 깨어난 직후에는 인터넷이 아직 안 붙었을 수 있어 최대 10분 기다린다
for i in $(seq 1 20); do
  curl -s -m 10 -o /dev/null https://m.stock.naver.com && break
  sleep 30
done

OUT="$(/usr/bin/python3 scripts/build_trend_dashboard.py --publish 2>&1)"; CODE=$?
echo "$OUT"
DONE="$(echo "$OUT" | grep '^갱신함 ' | sed 's/^갱신함 //')"
notify() { /usr/bin/osascript -e 'on run a' -e 'display notification (item 1 of a) with title "3선 추세선"' -e 'end run' "$1"; }
if [ -n "$DONE" ]; then notify "$DONE"; elif [ $CODE -ne 0 ]; then notify "갱신 실패. 로그를 확인하세요."; fi

# 지난번에 올리지 못한 것도 함께 올린다
if git remote get-url origin >/dev/null 2>&1; then
  git add -A
  git diff --cached --quiet || git commit -q -m "추세선 갱신: ${DONE:-파일 변경}"
  if [ "$(git rev-parse HEAD)" != "$(git rev-parse -q --verify origin/main)" ]; then
    if git push -q origin HEAD:main; then echo "GitHub 에 올림"; else echo "GitHub 올리기 실패"; notify "GitHub 에 올리지 못했습니다."; CODE=1; fi
  fi
fi
exit $CODE
