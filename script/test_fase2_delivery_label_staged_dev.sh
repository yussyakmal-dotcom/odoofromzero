#!/usr/bin/env bash
# DEV staged source only; no live deployment, module upgrade, or commit.
set -Eeuo pipefail
[[ "$(hostname -s)" == odoo19c ]] || { echo STOP_WRONG_HOST; exit 1; }
cd "$(dirname "$0")/.."
MODE="${1:---no-scrap}"
case "$MODE" in --no-scrap|--scrap) ;; *) echo STOP_INVALID_MODE; exit 1;; esac
PY=/opt/odoo19/venv/bin/python3
CONF=/etc/odoo19.conf
LIVE=/opt/odoo19/custom-addons
CANDIDATE=588956c82480f68794ce1794543a70949d2bdd8c
BASE=c51f9a3541dde1ce8de995e8eb5b091975766b78
SCRAP_BASE=f856e0607daacdf9182333ad04d1448cdabae583
git merge-base --is-ancestor "$CANDIDATE" origin/main
sudo -v
CONFIGURED="$(sudo "$PY" - "$CONF" <<'PY'
import configparser,sys
c=configparser.RawConfigParser(strict=False)
assert c.read(sys.argv[1])
print(c.get("options","addons_path"))
PY
)"
STAGE="$(mktemp -d /tmp/ya-delivery-label-qa.XXXXXXXX)"
trap 'sudo rm -rf -- "$STAGE"' EXIT
chmod 755 "$STAGE"
for addon in ya_finished_packing_transfer ya_packing_store_delivery ya_sale_production_capacity; do
    sudo test -f "$LIVE/$addon/__manifest__.py"
    sudo cp -a "$LIVE/$addon" "$STAGE/$addon"
done
FILES=(
ya_finished_packing_transfer/models/finished_packing.py
ya_packing_store_delivery/models/store_delivery.py
ya_sale_production_capacity/models/final_packing_delivery_bridge.py
ya_sale_production_capacity/models/finished_packing_integration.py
ya_sale_production_capacity/models/mo2_finished_goods_wave.py
ya_sale_production_capacity/models/mo_scrap_guard.py
)
for rel in "${FILES[@]}"; do
    ref="$BASE"
    [[ "$rel" != */mo_scrap_guard.py ]] || ref="$SCRAP_BASE"
    git show "$ref:addons/$rel" > "$STAGE/base.py"
    sudo cmp -s "$STAGE/base.py" "$LIVE/$rel" || { echo "STOP_LIVE_BASELINE_DRIFT: $rel"; exit 1; }
    git show "$CANDIDATE:addons/$rel" > "$STAGE/new.py"
    sudo install -m 0644 "$STAGE/new.py" "$STAGE/$rel"
    echo "STAGED_ONLY: $rel"
done
rm "$STAGE/base.py" "$STAGE/new.py"
sudo find "$STAGE" -type d -name __pycache__ -prune -exec rm -rf {} +
sudo "$PY" -c 'from pathlib import Path; import sys; [compile(p.read_bytes(),str(p),"exec") for p in Path(sys.argv[1]).rglob("*.py")]' "$STAGE"
echo STAGED_SOURCE_COMPILE_PASS
YA_LABEL_MODE="$MODE" python3 - <<'PY' | sudo -u odoo19 env YA_ROLLBACK_MIXED_WAVES_TEST=YES YA_LABEL_STAGE="$STAGE" PYTHONDONTWRITEBYTECODE=1 "$PY" /opt/odoo19/odoo/odoo-bin shell -c "$CONF" -d erp-yussyakmal-mrp-test-RO_SO --addons-path="$STAGE,$CONFIGURED" --no-http
from pathlib import Path
import os
fixture=Path("script/test_fase2_mixed_consumption_linked_waves_rollback.py").read_text()
prelude="""import inspect,os
from pathlib import Path
from odoo.addons.ya_finished_packing_transfer.models import finished_packing
from odoo.addons.ya_packing_store_delivery.models import store_delivery
from odoo.addons.ya_sale_production_capacity.models import final_packing_delivery_bridge, finished_packing_integration, mo2_finished_goods_wave, mo_scrap_guard
from odoo.addons.ya_store_ro.models.date_labels import format_ymondd
stage=Path(os.environ["YA_LABEL_STAGE"]).resolve()
for module in (finished_packing,store_delivery,final_packing_delivery_bridge,finished_packing_integration,mo2_finished_goods_wave,mo_scrap_guard):
    assert Path(module.__file__).resolve().is_relative_to(stage),("STOP_WRONG_LOADED_SOURCE",module.__file__)
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO"
print("ALL_SIX_STAGED_MODULES_LOADED_PASS")
"""
anchor='    before_fg={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in expected_fg}'
assert fixture.count(anchor)==1
scrap_hook='''    label="%s %s"%(format_ymondd(day),slot)
    action=mo.button_scrap()
    assert action["res_model"]=="stock.scrap"
    assert action["context"]["default_origin"]=="%s / Pengiriman %s"%(kitchen.code,label)
    assert action["context"]["default_production_id"]==mo.id
    assert action==mo.action_ya_scrap_from_list()
    print("NATIVE_SCRAP_SOURCE_DEFAULT_AND_SHORTCUT_PASS:",action["context"]["default_origin"])
'''
if os.environ["YA_LABEL_MODE"]=="--scrap":
    scrap_hook+='''
    scrap=remember(mo.env["stock.scrap"].with_context(action["context"]).create({"scrap_qty":1}))
    assert scrap.origin=="%s / Pengiriman %s"%(kitchen.code,label)
    scrap.action_validate()
    assert scrap.state=="done" and scrap.production_id==mo
    remember(scrap.move_ids)
    expected_fg[product.id]-=1
    expected_waves[("MO1",product.id)]-=1
    print("NATIVE_SCRAP_ORIGIN_AND_NET_QTY_PASS:",scrap.name,scrap.origin)
'''
# Deliberate orphan origins in rollback savepoints prove the exact legacy and suffix
# duplicate patterns still reject on the changed net MO1 and MO2 paths.
scrap_hook+='''
    for prefix,error in [("YA-MO2-FG-%s"%lines[0].mo_id.id,"Unlinked/duplicate MO2 FG picking origin")]:
        for origin in (prefix,prefix+" / "+label):
            try:
                with env.cr.savepoint():
                    Picking.create({"company_id":company.id,"picking_type_id":kitchen.int_type_id.id,
                        "location_id":kitchen.lot_stock_id.id,"location_dest_id":pck.lot_stock_id.id,"origin":origin})
                    reject(batch.action_ya_fg_move_to_packing,UserError,error)
                    raise UndoLabelTest()
            except UndoLabelTest:
                env.invalidate_all()
    print("MO2_OLD_AND_SUFFIX_DUPLICATE_GUARD_PASS")
'''
if os.environ["YA_LABEL_MODE"]=="--scrap":
    scrap_hook+='''
    prefix="YA-FG-%s-%s"%(batch.id,kitchen.code)
    for origin in (prefix,prefix+" / "+label):
        try:
            with env.cr.savepoint():
                Picking.create({"company_id":company.id,"picking_type_id":kitchen.int_type_id.id,
                    "location_id":kitchen.lot_stock_id.id,"location_dest_id":pck.lot_stock_id.id,"origin":origin})
                reject(batch.action_ya_fg_move_to_packing,UserError,"Unlinked/duplicate MO1 FG origin")
                raise UndoLabelTest()
        except UndoLabelTest:
            env.invalidate_all()
    print("MO1_OLD_AND_SUFFIX_DUPLICATE_GUARD_PASS")
'''
fixture=fixture.replace(anchor,"    class UndoLabelTest(Exception): pass\n"+scrap_hook+anchor,1)
anchor='    print("NATIVE_YIELD_RECEIPT_PROOFS:",supply["receipt_proofs"])'
assert fixture.count(anchor)==1
fixture=fixture.replace(anchor,anchor+'''
    assert fg1.origin=="YA-FG-%s-%s / %s"%(batch.id,kitchen.code,label)
    for release_line in lines:
        assert release_line.ya_mo2_fg_picking_ids.origin=="YA-MO2-FG-%s / %s"%(release_line.mo_id.id,label)
    print("PACKING_MO1_MO2_SOURCE_DOCUMENT_PASS:",fg.mapped("origin"))
''',1)
anchor="    success=True\nfinally:"
assert fixture.count(anchor)==1
fixture=fixture.replace(anchor,'''
    # Continue the real native workflow; do not edit any existing picking.
    operator_batch=batch.with_user(packing).sudo(False)
    review_action=operator_batch.action_ya_final_packing_review()
    rw=remember(env["ya.final.packing.review.wizard"].with_user(packing).browse(review_action["res_id"]))
    rw.action_auto_allocate()
    rw.reason="Rollback QA delivery document identifiers"
    rw.action_save_review()
    rev=remember(env["ya.final.packing.review"].with_user(packing).search([("batch_id","=",batch.id)],limit=1))
    rev.action_release_paket()
    rel=remember(env["ya.final.packing.release"].with_user(packing).search([("batch_id","=",batch.id)]))
    assert len(rel)==1 and not rel.assembly_ids
    rev.action_generate_final_deliveries()
    dist=remember(env["ya.final.packing.distribution"].with_user(packing).search([("release_id","=",rel.id)]))
    assert len(dist)==1
    customer=remember(dist.customer_ids)
    dispatch=remember(dist.dispatch_ids)
    assert len(customer)==3 and len(dispatch)==1
    for order in early|late|late2:
        p=order.picking_ids
        assert len(p)==1 and p in customer and p.origin==order.name+" / "+label
        assert set(p.move_ids.sale_line_id.ids)==set(order.order_line.ids)
    assert dispatch.origin==batch.name+" / "+store.code
    print("CUSTOMER_DO_ORIGIN_AND_NATIVE_SO_LINK_PASS:",customer.mapped("origin"))
    if company.sudo().stock_move_email_validation:
        company.sudo().with_context(tracking_disable=True).write({"stock_move_email_validation":False})
    def validate_full(p):
        assert p.state=="assigned"
        assert all(m.product_uom.compare(m.quantity,m.product_uom_qty)==0 for m in p.move_ids)
        p.move_ids.write({"picked":True})
        p.move_ids.move_line_ids.write({"picked":True})
        p.with_context(skip_sms=True,mail_notify_force_send=False,skip_backorder=True,cancel_backorder=True).button_validate()
        assert p.state=="done"
    for order in early|late|late2:
        p=order.picking_ids.with_user(inventory)
        remember(p.move_ids)
        validate_full(p)
        assert all(l.product_uom_id.compare(l.qty_delivered,l.product_uom_qty)==0 for l in order.order_line)
    dispatch=dispatch.with_user(inventory)
    remember(dispatch.move_ids)
    # RO request is not the approved shipment. Existing auto_allocate uses
    # prorata_surplus for ordinary RO; keep its current behavior untouched.
    approved_rows=[r for r in rev.evidence["validated"]["rows"] if r["kind"]=="RO"]
    assert len(approved_rows)==1
    approved=approved_rows[0]
    assert approved["source_id"]==ro.id and approved["recipient_id"]==store.id
    assert approved["product_id"]==product.id and approved["qty_requested"]==4
    expected=approved["qty_allocated"]
    assert expected>0
    def picking_qty(p,field):
        assert p.move_ids and all(m.product_id==product for m in p.move_ids)
        return sum(m.product_uom._compute_quantity(m[field],product.uom_id,round=False) for m in p.move_ids)
    assert product.uom_id.compare(picking_qty(dispatch,"product_uom_qty"),expected)==0
    transit=dispatch.location_dest_id
    before_store=physical(product.id,store.lot_stock_id)
    before_transit=physical(product.id,transit)
    before_pck=physical(product.id,pck.lot_stock_id)
    print("RO_REQUEST_VS_APPROVED_SHIPMENT:",approved["qty_requested"],expected)
    validate_full(dispatch)
    assert product.uom_id.compare(picking_qty(dispatch,"quantity"),expected)==0
    receipt=remember(Picking.search([("ya_source_dispatch_id","=",dispatch.id)]))
    assert len(receipt)==1 and receipt.origin==dispatch.name+" / "+label
    assert receipt.ya_store_batch_id==batch and receipt.location_id==transit
    assert receipt.location_dest_id==store.lot_stock_id
    assert product.uom_id.compare(picking_qty(receipt,"product_uom_qty"),expected)==0
    assert abs(physical(product.id,store.lot_stock_id)-before_store)<1e-7
    assert abs(physical(product.id,transit)-before_transit-expected)<1e-7
    assert abs(physical(product.id,pck.lot_stock_id)-before_pck+expected)<1e-7
    remember(receipt.move_ids)
    receipt.action_assign()
    validate_full(receipt.with_user(inventory))
    assert product.uom_id.compare(picking_qty(receipt,"quantity"),expected)==0
    assert abs(physical(product.id,store.lot_stock_id)-before_store-expected)<1e-7, (
        "STORE_DELTA_MISMATCH",before_store,physical(product.id,store.lot_stock_id),expected)
    assert abs(physical(product.id,transit)-before_transit)<1e-7
    assert abs(physical(product.id,pck.lot_stock_id)-before_pck+expected)<1e-7
    print("APPROVED_DISPATCH_RECEIPT_AND_STOCK_DELTA_PASS:",expected)
    assert batch._ya_pp1_frozen_facts()==frozen and final._ya_pp2_frozen_facts()==pp2
    print("NATIVE_STORE_RECEIPT_ORIGIN_AND_STOCK_PASS:",receipt.origin)
    print("LABEL_ONLY_END_TO_END_PASS")
    success=True
finally:''',1)
print(prelude+fixture)
PY
echo "STAGED_DELIVERY_LABEL_ROLLBACK_PASS: $MODE"
echo NO_LIVE_DEPLOYMENT_NO_RESTART_NO_SCHEMA_CHANGE
