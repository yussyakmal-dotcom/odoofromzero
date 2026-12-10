#!/usr/bin/env bash
# Deploy only the four reviewed Fase2 MO1/MO2 yield Python files to DEV.
# Usage: bash script/deploy_fase2_mo_yield_minimal_dev.sh --check|--apply
# Standard workflow: cd ~/odoofromzero && git pull --ff-only && bash script/deploy_fase2_mo_yield_minimal_dev.sh --apply
# No database writes, no Odoo -u, no Fase1 addon edits. --apply restarts odoo19.
set -Eeuo pipefail
umask 077

MODE="${1:---check}"
case "$MODE" in
    --check|--apply) ;;
    *) echo "STOP: use --check or --apply" >&2; exit 2 ;;
esac

fail() { echo "STOP: $*" >&2; exit 1; }
HOST="$(hostname -s)"
[[ "$HOST" == "odoo19c" ]] || fail "Expected development host odoo19c, got $HOST"

REPO="${YA_REPO:-$HOME/odoofromzero}"
LIVE="/opt/odoo19/custom-addons/ya_sale_production_capacity/models"
TARGET_REF="origin/main"
# Fixed known-good source baseline before the four-file yield correction.
BASE_REF="5ff20aefb17eb229073726c09b03615aa7cb1a53"
PREFIX="addons/ya_sale_production_capacity/models"
FILES=(
  finished_packing_integration.py
  finished_packing_display.py
  final_packing_supply.py
  mo2_finished_goods_rules.py
)

[[ -d "$REPO" && -d "$LIVE" ]] || fail "Repo or existing deployed addon not found"
git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null || fail "Invalid Git checkout"
git -C "$REPO" rev-parse --verify "$TARGET_REF^{commit}" >/dev/null ||
    fail "Missing origin/main locally. Run git pull --ff-only"
git -C "$REPO" rev-parse --verify "$BASE_REF^{commit}" >/dev/null ||
    fail "Missing historical main baseline"
REMOTE="$(git -C "$REPO" remote get-url origin)"
[[ "$REMOTE" == *"yussyakmal-dotcom/odoofromzero"* ]] ||
    fail "Unexpected repository remote: $REMOTE"
[[ -f /etc/odoo19.conf ]] || fail "Odoo 19 configuration not found"
[[ -x /opt/odoo19/venv/bin/python3 ]] || fail "Odoo 19 Python not found"
[[ -f "$LIVE/finished_packing_integration.py" ]] || fail "Expected installed addon missing"
sudo systemctl is-active --quiet odoo19 || fail "odoo19 service is not active"

STAGE="$(mktemp -d /tmp/ya-mo-yield-pr3-stage.XXXXXXXX)"
BACKUP=""
DEPLOY_STARTED=0
DEPLOY_OK=0

cleanup() {
    rc=$?
    trap - EXIT
    if (( DEPLOY_STARTED == 1 && DEPLOY_OK == 0 )); then
        echo "ROLLBACK: deployment did not finish; restoring backed-up Python files" >&2
        for file in "${FILES[@]}"; do
            if [[ -f "$BACKUP/$file" ]]; then
                sudo cp -p "$BACKUP/$file" "$LIVE/$file" || true
            fi
        done
        sudo systemctl restart odoo19 || true
        echo "ROLLBACK_ATTEMPTED_BACKUP: $BACKUP" >&2
    fi
    rm -rf "$STAGE"
    exit "$rc"
}
trap cleanup EXIT

mkdir -p "$STAGE/new" "$STAGE/base"
echo "MODE: $MODE"
echo "HOST: $HOST"
echo "MAIN_COMMIT: $(git -C "$REPO" rev-parse --short "$TARGET_REF")"
echo "BASE_COMMIT: $(git -C "$REPO" rev-parse --short "$BASE_REF")"
git -C "$REPO" merge-base --is-ancestor "$BASE_REF" "$TARGET_REF" ||
    fail "Unexpected main history; cannot prove deployment baseline"

# Only four reviewed application files are eligible. Require current installed
# versions to equal the GitHub main baseline (or already equal the PR target).
# This prevents overwriting unrelated local hotfixes or a different addon version.
needs_update=0
for file in "${FILES[@]}"; do
    rel="$PREFIX/$file"
    git -C "$REPO" show "$BASE_REF:$rel" > "$STAGE/base/$file" ||
        fail "Cannot read baseline $rel"
    git -C "$REPO" show "$TARGET_REF:$rel" > "$STAGE/new/$file" ||
        fail "Cannot read PR target $rel"
    [[ -f "$LIVE/$file" && ! -L "$LIVE/$file" ]] || fail "Missing/symlink live file: $file"
    if sudo cmp -s "$STAGE/new/$file" "$LIVE/$file"; then
        echo "ALREADY_TARGET: $file"
    elif sudo cmp -s "$STAGE/base/$file" "$LIVE/$file"; then
        echo "READY_TO_UPDATE: $file"
        needs_update=$((needs_update + 1))
    else
        fail "$file differs from both historical main and current main. No files changed. Inspect live diff before deployment."
    fi
done

/opt/odoo19/venv/bin/python3 -m py_compile "$STAGE/new/"*.py ||
    fail "Python syntax failed before installation"
echo "PREFLIGHT_PYTHON_COMPILE: PASS"
echo "FILES_REQUIRING_UPDATE: $needs_update"

if [[ "$MODE" == "--check" ]]; then
    echo "CHECK_PASS: no files written, no restart"
    exit 0
fi

if (( needs_update == 0 )); then
    echo "ALREADY_INSTALLED: all four files equal current main; no restart"
    exit 0
fi

BACKUP="$(mktemp -d "$HOME/backup-fase2-mo-yield-pr3.XXXXXXXX")"
for file in "${FILES[@]}"; do
    sudo cp -p "$LIVE/$file" "$BACKUP/$file" ||
        fail "Could not back up $file; no deployment started"
done
echo "BACKUP: $BACKUP"

# Rollback is enabled immediately before the first live file replacement.
DEPLOY_STARTED=1
for file in "${FILES[@]}"; do
    if ! sudo cmp -s "$STAGE/new/$file" "$LIVE/$file"; then
        sudo cp "$STAGE/new/$file" "$LIVE/$file"
        sudo chown --reference="$BACKUP/$file" "$LIVE/$file"
        sudo chmod --reference="$BACKUP/$file" "$LIVE/$file"
        echo "UPDATED: $file"
    fi
done

for file in "${FILES[@]}"; do
    sudo cmp -s "$STAGE/new/$file" "$LIVE/$file" ||
        fail "Installed file mismatch: $file"
done

sudo systemctl restart odoo19 || fail "odoo19 restart failed"
sudo systemctl is-active --quiet odoo19 || fail "odoo19 not active after restart"
DEPLOY_OK=1
echo "DEPLOY_MAIN_MO_YIELD_DEV_PASS"
echo "ONLY_FOUR_FASE2_PYTHON_FILES_CHANGED: YES"
echo "ODOO19_SERVICE_ACTIVE: YES"
echo "DATABASE_WRITES: NONE"
echo "ADDON_UPGRADE: NONE"
echo "NATIVE_MO_TO_PCK_TEST: STILL_PENDING"
