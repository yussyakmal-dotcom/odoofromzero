"""Staged actor audit before installing inventory report; no database schema or stock writes.
Concatenate pinned inventory_source.py before this script, use existing DEV Odoo shell.
"""
import socket
from collections import Counter
from math import isclose
assert socket.gethostname().split(".")[0]=="odoo19c"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
try:
    operator=env["res.users"].sudo().browse(2).exists()
    assert operator and operator.active and operator.with_user(operator).has_group("ya_store_ro.group_ya_packing_admin")
    company=operator.company_id
    actor=env["stock.picking"].with_user(operator).with_context(allowed_company_ids=[company.id]).with_company(company).sudo(False).env
    assert not actor.su
    assert actor.user.has_group("stock.group_stock_user")
    rows,counts=read_inventory_rows(actor)
    print("STAGED_INVENTORY_COUNTS:",counts)
    assert rows and len(rows)==counts["rows"]
    keys={(r["batch_id"],r["stage"],r["warehouse_id"],r["product_id"]) for r in rows}
    assert len(keys)==len(rows)
    assert all(r["company_id"]==company.id and r["qty_required"]>0 for r in rows)
    assert all(0<=r["qty_requested"]<=r["qty_required"]+1e-7 for r in rows)
    for r in rows:
        if r["mode"]=="full":
            assert isclose(r["qty_required"],r["qty_requested"],rel_tol=0,abs_tol=1e-7)
        if r["transfer_known"]:
            assert isclose(r["delta_transfer"],r["qty_transferred"]-r["qty_requested"],rel_tol=0,abs_tol=1e-7)
        else:
            assert r["qty_transferred"]==r["delta_transfer"]==0
        if r["consumption_known"]:
            assert isclose(r["delta_consumption"],r["qty_consumed"]-r["qty_required"],rel_tol=0,abs_tol=1e-7)
        else:
            assert r["qty_consumed"]==r["delta_consumption"]==0
        if r["qty_requested"]==0:
            assert r["transfer_known"] and r["qty_transferred"]==0 and not r["picking_id"]
    print("INVENTORY_STAGE_SKU_UOM_AND_VARIANCE_PASS")
    matches=[r for r in rows if r["picking_id"] and actor["stock.picking"].browse(r["picking_id"]).name=="CDC/INT/00094" and actor["product.product"].browse(r["product_id"]).default_code=="10357"]
    assert len(matches)==1,matches
    r=matches[0]
    assert r["stage"]=="mr2" and r["mode"]=="full"
    assert actor["stock.warehouse"].browse(r["warehouse_id"]).code=="PST"
    assert (r["qty_required"],r["qty_requested"],r["qty_transferred"],r["qty_consumed"])==(1000,1000,1000,1000)
    assert r["transfer_known"] and r["consumption_known"]
    print("ACTUAL_PST_10357_MR2_PASS:",(1000,1000,1000,1000))
    print("REPORT_SCOPE_EXCLUSIONS:",{k:v for k,v in counts.items() if "excluded" in k or "historical" in k})
    print("NATIVE_SHORTAGE_ZERO_PENDING_CASES:",{k:counts.get(k,0) for k in ("mode_shortage","zero_transfer_rows","transfer_pending","consumption_pending")})
    print("STAGED_INVENTORY_ACTOR_READONLY_PASS")
finally:
    env.cr.rollback()
    print("BUSINESS_DATA_WRITES: NONE")
