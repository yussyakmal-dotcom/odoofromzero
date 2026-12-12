"""Targeted rollback-only DEV check: Tuna Pastry yield 80 -> 85, batch 74.
No review/release/DO creation. Native slot fence requires a temporary SQL write.
Keep the real lock and always roll back; no persistent business or fence writes.
"""
import socket
from odoo.addons.ya_sale_production_capacity.models.final_packing_supply import read_fg_picking_receipt
from odoo.addons.ya_sale_production_capacity.models.final_packing_demand import read_final_packing_demand
from odoo.addons.ya_sale_production_capacity.models.final_packing_proposal_rules import (
    auto_allocate, validate_proposal, source_digest)
from odoo.addons.ya_store_ro.models.allocation_rules import (
    allocate_capacity_prorata, allocate_surplus_prorata)

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
env.cr.rollback()
env.invalidate_all(flush=False)
# The native read adapter calls lock_ro_slot(), which upserts the slot fence.
# Do not bypass or patch the lock. The entire shell transaction is rolled back.
env.cr.execute("SET TRANSACTION READ WRITE")
env.cr.execute("SELECT revision FROM ya_consolidation_slot_fence WHERE delivery_date=%s AND slot=%s",
               ("2026-12-16","S2"))
fence_before=env.cr.fetchall()
print("MODE: ROLLBACK_ONLY_NATIVE_SLOT_FENCE")
try:
    batch=env["ya.packing.batch"].sudo().browse(74).exists()
    assert len(batch)==1 and str(batch.delivery_date)=="2026-12-16" and batch.slot=="S2", "STOP_BATCH_IDENTITY"
    line=batch.line_ids.filtered(lambda l:l.product_id.default_code=="12379")
    assert len(line)==1 and line.mo_id.name=="PST/MO/00054", "STOP_MO_IDENTITY"
    mo=line.mo_id
    company=mo.company_id
    batch=batch.with_company(company)
    product=mo.product_id
    pid=product.id
    wh=mo.picking_type_id.warehouse_id
    pck=env["stock.warehouse"].sudo().search([("code","=","PCK"),("company_id","=",company.id)])
    assert len(pck)==1
    pick=batch.ya_fg_transfer_ids.filtered(lambda p:p.ya_fg_kitchen_id==wh)
    assert len(pick)==1
    received,losses,_=read_fg_picking_receipt(pick,wh,pck.lot_stock_id,company)
    planned=mo.product_uom_id._compute_quantity(mo.product_qty,product.uom_id,round=False)
    done=sum(m.product_uom._compute_quantity(m.quantity,product.uom_id,round=False)
        for m in mo.move_finished_ids if m.state=="done" and m.product_id==product)
    assert mo.state=="done" and planned==80 and done==85 and received.get(pid)==85
    print("TUNA_NATIVE_YIELD_AND_RECEIPT_PASS:",mo.name,"PLAN",planned,"DONE",done,
          pick.name,"RECEIVED",received[pid],"LINKED_PCK_LOSS",losses.get(pid,0))
    review=env["ya.final.packing.review"].sudo().with_company(company).search([("batch_id","=",batch.id)],limit=1)
    release=env["ya.final.packing.release"].sudo().with_company(company).search([("batch_id","=",batch.id)])
    assert len(release)<=1
    print("BATCH:",batch.name,"REVIEW",review.id or False,"RELEASE",release.id or False)
    if release:
        evidence=release._verified_review()
        demand=evidence["demand"]
        validated=evidence["validated"]
        print("EVIDENCE_MODE: APPROVED_IMMUTABLE_REVIEW")
        dist=env["ya.final.packing.distribution"].sudo().with_company(company).search([("release_id","=",release.id)])
        assert len(dist)<=1
        if dist:
            for p in dist.customer_ids|dist.dispatch_ids:
                moves=p.move_ids.filtered(lambda m:m.product_id==product and m.state!="cancel")
                if moves:
                    print("TUNA_NATIVE_DELIVERY:",p.name,p.state,"DEMAND",sum(
                        m.product_uom._compute_quantity(m.product_uom_qty,product.uom_id,round=False) for m in moves),
                        "DONE",sum(m.product_uom._compute_quantity(m.quantity,product.uom_id,round=False)
                            for m in moves if m.state=="done"))
    else:
        # Use a real existing Packing Admin, never create a user or modify ACL.
        users=env["res.users"].sudo().search([
            ("active","=",True),("share","=",False),
            ("company_ids","in",[company.id])],order="id")
        operators=users.filtered(lambda u:u.with_user(u).has_group("ya_store_ro.group_ya_packing_admin"))
        assert operators, "STOP_NO_EXISTING_PACKING_ADMIN"
        operator=operators[0]
        operator_batch=batch.with_user(operator).with_context(
            allowed_company_ids=[company.id]).with_company(company).sudo(False)
        assert operator_batch.env.user.has_group("ya_store_ro.group_ya_packing_admin")
        operator_batch.check_access("read")
        print("EXISTING_PACKING_ADMIN_ID:",operator.id)
        demand=read_final_packing_demand(operator_batch)
        print("TUNA_CURRENT_SUPPLY_BEFORE_PROPOSAL:",
              next(r for r in demand["supply"]["rows"] if r["product_id"]==pid))
        proposal=auto_allocate(demand,allocate_capacity_prorata,allocate_surplus_prorata)
        validated=validate_proposal(demand,proposal)
        print("EVIDENCE_MODE: CURRENT_PURE_PREVIEW_NOT_APPROVAL")
        if review:
            print("SAVED_REVIEW_CURRENT_DIGEST_MATCH:",review.source_digest==source_digest(demand))
    supply=next(r for r in demand["supply"]["rows"] if r["product_id"]==pid)
    assert supply["mo1_mo2_received_qty"]==85, supply
    print("TUNA_POST_PRODUKSI_SUPPLY:",supply)
    for row in validated["rows"]:
        if row["product_id"]==pid or row["kind"] in ("SO_PAKET","RO_PAKET"):
            print("ALLOCATION_ROW:",row)
    balance=next(r for r in validated["component_balances"] if r["source_kind"]=="KITCHEN" and r["product_id"]==pid)
    print("TUNA_COMPONENT_BALANCE:",balance)
    print("TUNA_POST_PRODUKSI_EVIDENCE_PASS")
finally:
    env.cr.rollback()
    env.invalidate_all(flush=False)
    print("EXPLICIT_ROLLBACK_EXECUTED")
    with env.registry.cursor() as cr:
        cr.execute("SET TRANSACTION READ ONLY")
        cr.execute("SELECT revision FROM ya_consolidation_slot_fence WHERE delivery_date=%s AND slot=%s",
                   ("2026-12-16","S2"))
        after=cr.fetchall()
        assert after==fence_before, ("STOP_FENCE_CHANGED_OR_CONCURRENT_ACTIVITY",fence_before,after)
    print("SLOT_FENCE_ROLLBACK_VERIFIED")
    print("BUSINESS_DATA_WRITES: NONE COMMITTED")
print("TUNA_POST_PRODUKSI_ROLLBACK_AUDIT_PASS")
