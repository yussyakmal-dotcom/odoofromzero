#!/usr/bin/env bash
set -euo pipefail
[[ "$(hostname -s)" == odoo19c ]] || { echo STOP_WRONG_HOST; exit 1; }
cd "$(dirname "$0")/.."
BASE=c51f9a3541dde1ce8de995e8eb5b091975766b78
CANDIDATE=0439998af57d0577c17fc6bf2fb86bb32d968b76
PY=/opt/odoo19/venv/bin/python3
git merge-base --is-ancestor "$CANDIDATE" origin/main
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
while IFS= read -r path; do
    [[ "$path" == addons/*/models/*.py ]] || { echo "STOP_UNEXPECTED_PATH $path"; exit 1; }
    live="/opt/odoo19/custom-addons/${path#addons/}"
    git show "$BASE:$path" > "$STAGE/old.py"
    git show "$CANDIDATE:$path" > "$STAGE/new.py"
    sudo -u odoo19 "$PY" -c 'import sys; compile(sys.stdin.buffer.read(),sys.argv[1],"exec")' "$path" < "$STAGE/new.py"
    if sudo cmp -s "$STAGE/old.py" "$live"; then
        echo "LIVE_BASELINE_MATCH: $path"
    elif sudo cmp -s "$STAGE/new.py" "$live"; then
        echo "LIVE_ALREADY_CANDIDATE: $path"
    else
        echo "REVIEW_LIVE_SOURCE_DRIFT: $path"
    fi
done < <(git diff --name-only "$BASE" "$CANDIDATE")
echo "ACTIVE_ORIGIN_REFERENCE_SCAN_BEGIN"
# Inspect exact reference consumers in deployed custom code, including
# modules not in this candidate. These are audit evidence, not auto-approval.
sudo grep -RIn --include='*.py' -E 'YA-FG-|YA-MO2-FG-|[[:space:]]origin[[:space:]]*==|\.origin[[:space:]]*==|\("origin",[[:space:]]*"="|\(\x27origin\x27,[[:space:]]*\x27=\x27' /opt/odoo19/custom-addons || [[ $? == 1 ]]
echo "ACTIVE_ORIGIN_REFERENCE_SCAN_END"
sudo -u odoo19 "$PY" /opt/odoo19/odoo/odoo-bin shell -c /etc/odoo19.conf -d erp-yussyakmal-mrp-test-RO_SO --no-http < script/audit_fase2_delivery_schedule_origin_readonly.py
echo "DELIVERY_ORIGIN_PREFLIGHT_COMPLETE"
echo "NO_DEPLOYMENT_NO_RESTART_NO_WRITES"
