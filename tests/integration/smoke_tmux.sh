#!/usr/bin/env bash
set -euo pipefail

if ! command -v tmux >/dev/null 2>&1; then
    printf '%s\n' 'tmux is not installed; skipping integration smoke test'
    exit 0
fi

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
SOCKET_NAME="deep-history-test-$$"
TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/tmux-deep-history-test.XXXXXX")"
CONFIG_FILE="$TEMP_DIR/tmux.conf"
STATE_DIR="$TEMP_DIR/state"
MIRROR_LOG="$TEMP_DIR/farm.log"

logger_is_running() {
    local metadata
    [[ -d "$STATE_DIR" ]] || return 1
    while IFS= read -r metadata; do
        if grep -qE '"status": "(starting|active|closing)"' "$metadata"; then
            return 0
        fi
    done < <(find "$STATE_DIR" -type f -name metadata.json -print 2>/dev/null)
    [[ -n "$(find "$STATE_DIR" -type f -name logger.ready -print -quit 2>/dev/null)" ]]
}

wait_for_logger_stop() {
    local _
    for _ in $(seq 1 200); do
        logger_is_running || return 0
        sleep 0.05
    done
    return 1
}

cleanup() {
    tmux -L "$SOCKET_NAME" kill-server >/dev/null 2>&1 || true
    wait_for_logger_stop || true
    rm -rf "$TEMP_DIR"
}
trap cleanup EXIT INT TERM HUP

cat > "$CONFIG_FILE" <<EOF_CONFIG
set -g @deep-history-auto-start 'off'
set -g @deep-history-capture-existing 'off'
set -g @deep-history-path '$STATE_DIR'
set -g @deep-history-quiet 'on'
run-shell '$ROOT_DIR/tmux-deep-history.tmux'
EOF_CONFIG

tmux -L "$SOCKET_NAME" -f "$CONFIG_FILE" new-session -d -s deep-history-smoke

for _ in $(seq 1 50); do
    ROOT_VALUE="$(tmux -L "$SOCKET_NAME" show-options -gqv '@deep-history-root' 2>/dev/null || true)"
    [[ "$ROOT_VALUE" == "$ROOT_DIR" ]] && break
    sleep 0.05
done

[[ "${ROOT_VALUE:-}" == "$ROOT_DIR" ]]

tmux -L "$SOCKET_NAME" run-shell \
    "$ROOT_DIR/bin/tmux-deep-history start -t deep-history-smoke:0.0 --no-capture-existing --mirror-output '$MIRROR_LOG'"

[[ "$(tmux -L "$SOCKET_NAME" display-message -p -t deep-history-smoke:0.0 '#{pane_pipe}')" == "1" ]]
[[ "$(tmux -L "$SOCKET_NAME" show-options -pqv -t deep-history-smoke:0.0 '@deep-history-owned')" == "1" ]]

tmux -L "$SOCKET_NAME" send-keys -t deep-history-smoke:0.0 \
    "printf 'tmux-deep-history-smoke-output\\n'" Enter

FOUND_OUTPUT=0
for _ in $(seq 1 100); do
    if grep -R -a -q 'tmux-deep-history-smoke-output' "$STATE_DIR" 2>/dev/null; then
        FOUND_OUTPUT=1
        break
    fi
    sleep 0.05
done
if [[ "$FOUND_OUTPUT" != "1" ]]; then
    printf '%s\n' 'pane output did not reach the live transcript before timeout' >&2
    find "$STATE_DIR" -type f -print >&2 || true
    exit 1
fi
grep -a -q 'tmux-deep-history-smoke-output' "$MIRROR_LOG"

tmux -L "$SOCKET_NAME" run-shell \
    "$ROOT_DIR/bin/tmux-deep-history stop -t deep-history-smoke:0.0"

wait_for_logger_stop

tmux -L "$SOCKET_NAME" run-shell \
    "$ROOT_DIR/bin/tmux-deep-history status --json > '$TEMP_DIR/status.json'"
python3 -m json.tool "$TEMP_DIR/status.json" >/dev/null

printf '%s\n' 'tmux integration smoke test passed'
