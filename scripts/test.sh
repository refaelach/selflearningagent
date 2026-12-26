#!/bin/bash
# Every test there is, in parts that run at the same time. It makes what the tests need by itself (the first time: a few minutes).
# A test that was skipped because something is missing counts as a failure: "green" has to mean that the product was tested.
#   bash scripts/test.sh            Needs uv, and Docker for the employees' computers (without Docker it says so, and those are not run)
cd "$(dirname "$0")/.." || exit 1
E=${TEST_ENVS:-$PWD/.test-envs}; OUT=$(mktemp -d); export NO_PROXY=127.0.0.1,localhost
[ -n "$CHROMIUM" ] || export PLAYWRIGHT_BROWSERS_PATH=$E/chromium
HERMES=$(grep -oP '^HERMES=\K\w+' deploy/setup.sh); mkdir -p "$E"
pins() { grep -oE '[a-z][a-z-]*==[0-9.]+' "$1"; }
[ -e "$E/web" ] || { uv venv -q --python 3.13 "$E/web" && uv pip install -q --python "$E/web/bin/python" -r deploy/requirements.txt -r deploy/requirements-test.txt; } || exit 1
[ -e "$E/pdf" ] || { uv venv -q --python 3.13 "$E/pdf" && uv pip install -q --python "$E/pdf/bin/python" $(pins deploy/computer/Dockerfile); } || exit 1
[ -e "$E/browser" ] || { uv venv -q --python 3.13 "$E/browser" && uv pip install -q --python "$E/browser/bin/python" $(pins deploy/browser/Dockerfile) && [ -n "$CHROMIUM" ] || "$E/browser/bin/python" -m playwright install --with-deps chromium; } || exit 1
[ -e "$E/hermes" ] || { git init -q "$E/hermes-code" && git -C "$E/hermes-code" fetch -q --depth 1 https://github.com/NousResearch/hermes-agent "$HERMES" && git -C "$E/hermes-code" checkout -q FETCH_HEAD \
  && uv venv -q --python 3.14 "$E/hermes" && (cd "$E/hermes-code" && uv pip install -q --python "$E/hermes/bin/python" -e ".[anthropic,bedrock,mcp]" aiohttp==3.14.5); } || exit 1
[ -n "$CHROMIUM" ] || CHROMIUM=$("$E/browser/bin/python" -c "from playwright.sync_api import sync_playwright as s; p = s().start(); print(p.chromium.executable_path); p.stop()"); export CHROMIUM       # the tests start it with an empty environment
export HERMES_PYTHON=$E/hermes/bin/python PDF_PYTHON=$E/pdf/bin/python BROWSER_PYTHON=$E/browser/bin/python
if docker info >/dev/null 2>&1; then
  PORTAL_COMPUTER=office-computer:$(sha256sum deploy/computer/Dockerfile | cut -c1-12); export PORTAL_COMPUTER
  docker image inspect "$PORTAL_COMPUTER" >/dev/null 2>&1 || docker build -q -t "$PORTAL_COMPUTER" deploy/computer >/dev/null || exit 1
else echo "No Docker here: tests/test_portal_computer.py is NOT run."; fi

part() { local name=$1; shift; timeout 600 "$E/web/bin/python" -m pytest -q -rs -p no:warnings "$@" > "$OUT/$name" 2>&1; echo $? > "$OUT/$name.code"; }
named() { ls tests/test_portal*.py tests/test_folder.py | grep -vE "test_portal_(google|whatsapp|house|people|voice|outside|clock|queue|internet|browser|hermes|google_hermes|computer)\.py"; }
part google tests/test_portal_google.py &
part whatsapp tests/test_portal_whatsapp.py &
part people tests/test_portal_{house,people,voice,outside}.py &
part clock tests/test_portal_{clock,queue,internet}.py &
part browser tests/test_portal_browser.py &
part hermes tests/test_portal_hermes.py &
part hermes-google tests/test_portal_google_hermes.py &
part product $(named) &
part engine $(ls tests/test_*.py | grep -vE "test_portal|test_folder") &
[ -z "$PORTAL_COMPUTER" ] || part computer tests/test_portal_computer.py &
wait
bad=0
for f in "$OUT"/*.code; do
  name=$(basename "$f" .code); log=$OUT/$name
  printf '%-14s %s\n' "$name" "$(tail -1 "$log")"
  if [ "$(cat "$f")" != 0 ]; then bad=1; grep -B14 -E "^(E  |FAILED|ERROR)" "$log" | cut -c1-300 | head -90; fi
  if grep -q "^SKIPPED" "$log"; then bad=1; echo "  skipped, so not tested:"; grep "^SKIPPED" "$log" | cut -c1-200; fi
done
rm -rf "$OUT"; [ $bad = 0 ] && echo "ALL GOOD" || echo "NOT GOOD"
exit $bad
