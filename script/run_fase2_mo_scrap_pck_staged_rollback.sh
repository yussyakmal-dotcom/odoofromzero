#!/usr/bin/env bash
# Run the candidate Scrap/PCK code in a temporary addon copy, without
# deploying it to live DEV or restarting/upgrading Odoo.
set -Eeuo pipefail
[[ "$(hostname -s)" == "odoo19c" ]] || { echo STOP_WRONG_DEV_HOST; exit 1; }
cd "$(dirname "$0")/.."
CONF=/etc/odoo19.conf
PY=/opt/odoo19/venv/bin/python3
BASE=9e6be36e8c699b6cdebf15d17e00dbfa22b2c3f4
CANDIDATE=f856e0607daacdf9182333ad04d1448cdabae583
ADDON=ya_sale_production_capacity
MODE="${1:---scrap}"
case "$MODE" in --scrap|--yield-regression|--operator-scrap|--mo2-first) ;; *) echo "STOP_UNKNOWN_MODE: $MODE"; exit 2;; esac
sudo -v
git merge-base --is-ancestor "$CANDIDATE" origin/main
CONFIGURED="$(sudo "$PY" - "$CONF" <<'PY'
import configparser,sys
cfg=configparser.RawConfigParser(strict=False)
assert cfg.read(sys.argv[1])
print(cfg.get("options","addons_path"))
PY
)"
IFS=',' read -ra ROOTS <<< "$CONFIGURED"
LIVE=""
for root in "${ROOTS[@]}"; do
    root="$(echo "$root" | xargs)"
    if sudo test -f "$root/$ADDON/__manifest__.py"; then
        [[ -z "$LIVE" ]] || { echo STOP_MULTIPLE_LIVE_ADDONS; exit 1; }
        LIVE="$root/$ADDON"
    fi
done
[[ "$LIVE" == "/opt/odoo19/custom-addons/$ADDON" ]] || { echo "STOP_UNEXPECTED_LIVE_ADDON: $LIVE"; exit 1; }
STAGE="$(mktemp -d /tmp/ya-scrap-pck-qa.XXXXXXXX)"
trap 'sudo rm -rf -- "$STAGE"' EXIT
chmod 755 "$STAGE"
sudo cp -a "$LIVE" "$STAGE/$ADDON"
FILES=(__init__.py finished_packing_integration.py mo2_finished_goods_wave.py final_packing_supply.py finished_packing_display.py mo_scrap_reconciliation_rules.py mo_scrap_native_source.py mo_scrap_guard.py)
for file in "${FILES[@]}"; do
    rel="addons/$ADDON/models/$file"
    git show "$CANDIDATE:$rel" > "$STAGE/candidate.py"
    if sudo test -e "$LIVE/models/$file"; then
        if git show "$BASE:$rel" > "$STAGE/base.py" 2>/dev/null; then
            sudo cmp -s "$STAGE/base.py" "$LIVE/models/$file" || {
                echo "STOP_LIVE_BASELINE_MISMATCH: $file"; exit 1; }
        else
            sudo cmp -s "$STAGE/candidate.py" "$LIVE/models/$file" || {
                echo "STOP_UNEXPECTED_NEW_LIVE_FILE: $file"; exit 1; }
        fi
    elif [[ "$file" != mo_scrap_*.py ]]; then
        echo "STOP_MISSING_LIVE_FILE: $file"; exit 1
    fi
    sudo install -m 0644 "$STAGE/candidate.py" "$STAGE/$ADDON/models/$file"
done
rm -f "$STAGE/candidate.py" "$STAGE/base.py"
sudo find "$STAGE/$ADDON" -type d -name __pycache__ -prune -exec rm -rf {} +
sudo "$PY" -c 'from pathlib import Path; import sys; [compile(p.read_bytes(),str(p),"exec") for p in Path(sys.argv[1]).rglob("*.py")]' "$STAGE/$ADDON"
echo "STAGED_CANDIDATE_COMPILE_PASS: $CANDIDATE"
echo "LIVE_ADDON_UNCHANGED: $LIVE"
YA_SCRAP_STAGED_TEST_MODE="$MODE" python3 - <<'PY' | sudo -u odoo19 env YA_ROLLBACK_MO_SCRAP_TEST=YES YA_ROLLBACK_MO_YIELD_TEST=YES YA_SCRAP_STAGED_ADDON="$STAGE/$ADDON" PYTHONDONTWRITEBYTECODE=1 "$PY" /opt/odoo19/odoo/odoo-bin shell -c "$CONF" -d erp-yussyakmal-mrp-test-RO_SO --addons-path="$STAGE,$CONFIGURED" --no-http
import os
from pathlib import Path
mode=os.environ["YA_SCRAP_STAGED_TEST_MODE"]
fixture=Path("script/test_fase2_mo_scrap_native_rollback.py" if mode!="--yield-regression"
    else "script/test_fase2_mo_yield_fixture_rollback.py").read_text()
prelude='''import os, inspect
from pathlib import Path
from odoo.addons.ya_sale_production_capacity.models import mo_scrap_guard, mo_scrap_native_source, final_packing_supply
stage=Path(os.environ["YA_SCRAP_STAGED_ADDON"]).resolve()
for module in (mo_scrap_guard, mo_scrap_native_source, final_packing_supply):
    assert Path(module.__file__).resolve().is_relative_to(stage), ("STOP_LIVE_MODULE_LOADED",module.__file__)
for model,method in (("ya.packing.batch","action_ya_fg_move_to_packing"),
                     ("ya.packing.batch","_compute_ya_fg_display"),
                     ("ya.sale.mo2.release.line","_ya_create_mo2_fg_transfer"),
                     ("stock.scrap","do_scrap")):
    path=Path(inspect.getsourcefile(getattr(type(env[model]),method))).resolve()
    assert path.is_relative_to(stage),("STOP_LIVE_METHOD_LOADED",model,method,str(path))
    print("STAGED_RUNTIME_METHOD:",model,method,path)
'''
hook='''    # Candidate native guard must reject taking another MO's output, even
    # when the exact shared kitchen still has spare physical stock.
    def draft_fg(native,qty):
        return remember(native.env["stock.scrap"].create({
            "production_id":native.id,"company_id":company.id,
            "product_id":native.product_id.id,"product_uom_id":native.product_id.uom_id.id,
            "scrap_qty":qty,"location_id":native.location_dest_id.id,
            "scrap_location_id":loss.id,"should_replenish":False,
            "scrap_reason_tag_ids":[(6,0,tag.ids)]}))
    too_much=draft_fg(mo,250)
    reject(too_much.do_scrap,UserError,"exceeds remaining MO")
    too_much.unlink()
    posted=mo.scrap_ids.filtered(lambda s:s.state=="done")
    assert len(posted)==1
    reject(lambda:posted.write({"scrap_qty":2}),UserError,"immutable")
    print("SCRAP_MO_ENTITLEMENT_AND_IMMUTABLE_PROOF_PASS")
    # Use a native temporary reservation, never a quant edit.
    free0=exact_stock(product.id,kitchen.lot_stock_id)
    free=free0[0]-free0[1]
    assert free>=497
    hold=remember(batch.env["stock.picking"].create({
        "company_id":company.id,"picking_type_id":kitchen.int_type_id.id,
        "location_id":kitchen.lot_stock_id.id,"location_dest_id":pck.lot_stock_id.id,
        "origin":"QA SCRAP RESERVED STOCK ROLLBACK"}))
    holdmove=remember(batch.env["stock.move"].create({
        "picking_id":hold.id,"company_id":company.id,"product_id":product.id,
        "product_uom":product.uom_id.id,"product_uom_qty":free,
        "location_id":kitchen.lot_stock_id.id,"location_dest_id":pck.lot_stock_id.id}))
    hold.action_confirm()
    hold.action_assign()
    assert hold.state=="assigned" and abs(holdmove.quantity-free)<1e-7
    assert exact_stock(product.id,kitchen.lot_stock_id)[0]-exact_stock(product.id,kitchen.lot_stock_id)[1]<1e-7
    pending=draft_fg(mo,1)
    reject(pending.do_scrap,UserError,"Stok bebas dapur")
    pending.unlink()
    hold.action_cancel()
    assert exact_stock(product.id,kitchen.lot_stock_id)==free0
    print("SCRAP_RESERVED_STOCK_GUARD_PASS")
    batch.invalidate_recordset()
    assert batch.ya_fg_display_status=="ready",batch.ya_fg_display_status
    assert "Scrap Dapur" in batch.ya_fg_detail_html and "Qty Netto" in batch.ya_fg_detail_html
    wanted={product.id:497,second_product.id:250}
    before_fg={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in wanted}
    batch.action_ya_fg_move_to_packing()
    fg1=remember(batch.ya_fg_transfer_ids)
    fg2=remember(lines.mapped("ya_mo2_fg_picking_ids"))
    fg=fg1|fg2
    remember(fg.mapped("move_ids"))
    assert len(fg1)==1 and len(fg2)==2
    assert all(p.state=="done" and p.location_id==kitchen.lot_stock_id and
               p.location_dest_id==pck.lot_stock_id for p in fg)
    supply=read_final_packing_kitchen_supply(batch)
    expected={("MO1",product.id):249,("MO2",product.id):248,("MO2",second_product.id):250}
    assert {(r["wave"],r["product_id"]):r["qty"] for r in supply["receipt_proofs"]}==expected
    assert {r["product_id"]:r["mo1_mo2_received_qty"] for r in supply["rows"]}==wanted
    assert len(supply["scrap_proofs"])==2
    for pid,qty in wanted.items():
        assert abs(physical(pid,kitchen.lot_stock_id)-before_fg[pid][0]+qty)<1e-7
        assert abs(physical(pid,pck.lot_stock_id)-before_fg[pid][1]-qty)<1e-7
    print("NATIVE_NET_PCK_RECEIPT_PROOFS:",supply["receipt_proofs"])
    batch.invalidate_recordset()
    assert batch.ya_fg_display_status=="transferred",batch.ya_fg_display_status
    after_fg={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in wanted}
    batch.action_ya_fg_move_to_packing()
    assert set((batch.ya_fg_transfer_ids|lines.mapped("ya_mo2_fg_picking_ids")).ids)==set(fg.ids)
    assert after_fg=={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in wanted}
    late_scrap=draft_fg(mo,1)
    reject(late_scrap.do_scrap,UserError,"sebelum transfer Packing")
    late_scrap.unlink()
    print("NO_DOUBLE_TRANSFER_AND_LATE_KITCHEN_SCRAP_GUARD_PASS")
    # Native loss at PCK is a distinct transaction, not a rewrite of receipt.
    pck0=exact_stock(product.id,pck.lot_stock_id)
    assert pck0[0]-pck0[1]>=1
    pck_scrap=remember(batch.env["stock.scrap"].create({
        "picking_id":fg1.id,"product_id":product.id,"company_id":company.id,
        "product_uom_id":product.uom_id.id,"scrap_qty":1,"location_id":pck.lot_stock_id.id,
        "scrap_location_id":loss.id,"should_replenish":False,
        "scrap_reason_tag_ids":[(6,0,tag.ids)]}))
    pck_scrap.action_validate()
    assert pck_scrap.state=="done" and not pck_scrap.production_id
    remember(pck_scrap.move_ids)
    new_supply=read_final_packing_kitchen_supply(batch)
    assert new_supply["receipt_proofs"]==supply["receipt_proofs"]
    assert new_supply["scrap_proofs"]==supply["scrap_proofs"]
    row=next(r for r in new_supply["rows"] if r["product_id"]==product.id)
    assert row["pck_physical"]==pck0[0]-1 and row["pck_reserved"]==pck0[1]
    assert row["mo1_mo2_received_qty"]==497
    assert row["pck_linked_scrapped_qty"]==1 and row["remaining_receipt_qty"]==496
    assert row["slot_supply_upper_bound"]==min(496,row["pck_free"])
    assert new_supply["pck_scrap_proofs"]==[dict(picking_id=fg1.id,
        scrap_id=pck_scrap.id,move_id=pck_scrap.move_ids.id,product_id=product.id,qty=1)]
    batch.invalidate_recordset()
    assert batch.ya_fg_display_status=="transferred",batch.ya_fg_display_status
    assert "Scrap PCK:" in batch.ya_fg_detail_html
    from odoo.addons.ya_sale_production_capacity.models.final_packing_demand import read_final_packing_demand
    demand=read_final_packing_demand(batch)
    assert demand["supply"]==new_supply
    print("POST_PRODUKSI_READ_ONLY_NET_SUPPLY_PASS")
    print("PCK_SCRAP_RECEIPT_HISTORY_UNCHANGED_PASS:",row)
    assert batch._ya_pp1_frozen_facts()==frozen and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_store_delivery_ids and not batch.ya_package_assembly_mo_ids and not batch.allocation_ids
'''
needle="    success=True\nfinally:"
assert fixture.count(needle)==1
if mode in ("--operator-scrap","--mo2-first"):
    # The approved production guard requires PP2 finalized BEFORE any
    # MO1/MO2 native Produce. Prove that guard is preserved and then use
    # the existing native Scrap action with ordinary operator privileges.
    anchor='    issue_material(batch,"mr1","full")\n'
    assert fixture.count(anchor)==1
    fixture=fixture.replace(anchor,anchor+'''    reject(mo.button_mark_done,UserError,"PP2 wajib selesai")
    assert mo.state=="confirmed" and not Final.search_count([("batch_id","=",batch.id)])
    print("PP2_BEFORE_PRODUCE_GUARD_PRESERVED_PASS")
''',1)
    setup='    proof=[]\n'
    assert fixture.count(setup)==1
    fixture=fixture.replace(setup,'''    operator=remember(user("__ya_scrap_operator_rollback__@example.invalid",
        ["mrp.group_mrp_user","stock.group_stock_user"]))
    assert not operator.has_group("stock.group_stock_manager")
    assert not operator.has_group("mrp.group_mrp_manager")
    proof=[]
''',1)
    old_create='''        action=native.button_scrap()
        assert action["res_model"]=="stock.scrap"
        assert action["context"]["default_production_id"]==native.id
        assert pid in action["context"]["product_ids"]
        scrap=remember(native.env["stock.scrap"].with_context(action["context"]).create({
            "production_id":native.id,"company_id":company.id,"product_id":pid,
            "product_uom_id":native.product_id.uom_id.id,"scrap_qty":qty,
            "location_id":source_stock.id,"scrap_location_id":loss.id,
            "scrap_reason_tag_ids":[(6,0,tag.ids)],"should_replenish":False}))'''
    new_create='''        operator_mo=native.with_user(operator)
        action=operator_mo.button_scrap()
        assert action["res_model"]=="stock.scrap"
        assert action["context"]["default_production_id"]==native.id
        assert action["context"]["product_ids"]==[pid]
        assert action["context"]["default_product_id"]==pid
        assert action["context"]["default_location_id"]==source_stock.id
        assert action["context"]["default_scrap_location_id"]==loss.id
        scrap=remember(operator_mo.env["stock.scrap"].with_context(action["context"]).create({
            "scrap_qty":qty,"scrap_reason_tag_ids":[(6,0,tag.ids)]}))
        assert scrap.production_id==native and scrap.product_id==native.product_id
        assert scrap.create_uid==operator and not scrap.should_replenish'''
    assert fixture.count(old_create)==1
    fixture=fixture.replace(old_create,new_create,1)
    anchor="        move=remember(scrap.move_ids)"
    assert fixture.count(anchor)==1
    fixture=fixture.replace(anchor,
        "        assert scrap.write_uid==operator\n        scrap=scrap.with_env(native.env)\n        move=remember(scrap.move_ids)",1)
    fixture=fixture.replace("    assert len(proof)==2",
        '    print("NATIVE_MO1_MO2_OPERATOR_SCRAP_PASS")\n    assert len(proof)==2',1)
if mode=="--mo2-first":
    # Owner clarification: PP1/PP2 are ordered planning stages; actual
    # MO1 and MO2 completion is independent. Produce and scrap MO2 while
    # MO1 is still unfinished, then finish MO1 and perform one-click PCK.
    begin=fixture.index("    loss=env[")
    loop=fixture.index("    for native in mos:",begin)
    end=fixture.index('    print("NATIVE_MO1_MO2_OPERATOR_SCRAP_PASS")',loop)
    setup=fixture[begin:loop]
    scrap_body=fixture[loop:end]
    assert scrap_body.startswith("    for native in mos:\n")
    assert scrap_body.count("            continue\n")==1
    scrap_helper=scrap_body.replace("    for native in mos:\n","    def scrap_one(native):\n",1).replace(
        "            continue\n","            return\n",1)
    fixture=fixture[:begin]+fixture[end:]
    anchor="    for native in mos:\n"
    assert fixture.count(anchor)==1
    fixture=fixture.replace(anchor,setup+scrap_helper+
        "    for native in mos.sorted(key=lambda m:(m.id==mo.id,m.product_id.id!=product.id,m.id)):\n",1)
    anchor='        expected_waves[(wave,fg_pid)]=actual\n'
    assert fixture.count(anchor)==1
    fixture=fixture.replace(anchor,anchor+'''        scrap_one(native)
        if wave=="MO2" and native.product_id==product:
            assert mo.state not in ("done","cancel")
            assert native.state=="done" and native.scrap_ids.filtered(lambda s:s.state=="done")
            assert not batch.ya_fg_transfer_ids and not lines.mapped("ya_mo2_fg_picking_ids")
            batch.invalidate_recordset()
            assert batch.ya_fg_display_status=="waiting_mo",batch.ya_fg_display_status
            reject(batch.action_ya_fg_move_to_packing,UserError,"Semua MO1/MO2 harus Done")
            assert not batch.ya_fg_transfer_ids and not lines.mapped("ya_mo2_fg_picking_ids")
            print("MO2_DONE_AND_SCRAP_WITH_MO1_UNFINISHED_PASS:",native.name,mo.name,mo.state)
''',1)
    # Original proof loop assertions compare sorted MO1/MO2, so no
    # hardcoded chronological completion order is needed.
if mode!="--yield-regression":
    fixture=fixture.replace(needle,hook+needle)
    fixture=fixture.replace("PCK_TRANSFER_NOT_EXECUTED: YES","PCK_TRANSFER_NOT_EXECUTED_BEFORE_SCRAP: YES")
    fixture=fixture.replace("NATIVE_MO1_MO2_SCRAP_ROLLBACK_PASS",
        "NATIVE_MO2_FIRST_INDEPENDENT_PRODUCTION_SCRAP_PASS" if mode=="--mo2-first"
        else "NATIVE_MO_SCRAP_OPERATOR_AND_PCK_PASS" if mode=="--operator-scrap"
        else "NATIVE_MO_SCRAP_NET_PCK_STAGED_ROLLBACK_PASS")
else:
    regression='''    assert not supply.get("scrap_proofs") and not supply.get("pck_scrap_proofs")
    assert expected_waves=={("MO1",product.id):249,("MO2",product.id):252,
                           ("MO2",second_product.id):250}
    batch.invalidate_recordset()
    assert batch.ya_fg_display_status=="transferred",batch.ya_fg_display_status
    from odoo.addons.ya_sale_production_capacity.models.final_packing_demand import read_final_packing_demand
    assert read_final_packing_demand(batch)["supply"]==supply
    print("NO_SCRAP_YIELD_POST_PRODUKSI_REGRESSION_PASS")
'''
    fixture=fixture.replace(needle,regression+needle)
    fixture=fixture.replace("NATIVE_MO1_MO2_FG_VARIANCE_ROLLBACK_PASS",
        "NATIVE_YIELD_ON_SCRAP_CANDIDATE_REGRESSION_PASS")
compile(prelude+fixture,"staged_scrap_pck_fixture","exec")
print(prelude+fixture)
PY
echo "NO_LIVE_DEPLOY_NO_RESTART_NO_UPGRADE"
