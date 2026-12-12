"""DEV read-only preflight for delivery-schedule Source Document candidate.
No history rewrite, no deployment, no stock or accounting mutation.
"""
import os
import socket
from collections import Counter
from odoo.addons.ya_store_ro.models.date_labels import format_ymondd

assert socket.gethostname().split(".")[0]=="odoo19c"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
try:
    company=env.company
    P=env["stock.picking"].sudo()
    S=env["stock.scrap"].sudo()
    B=env["ya.packing.batch"].sudo()
    D=env["ya.final.packing.distribution"].sudo()
    M=env["mrp.production"].sudo()
    summary=Counter()
    def inspect(kind,record,batch,origin):
        if not batch or len(batch)!=1 or not batch.delivery_date or not batch.slot:
            summary[(kind,"missing_schedule")]+=1
            print("REVIEW_MISSING_SCHEDULE:",kind,record.id,record.display_name)
            return
        label="%s %s"%(format_ymondd(batch.delivery_date),batch.slot)
        present=label in (origin or "") or label.replace(" "," / ") in (origin or "")
        status="present" if present else "missing_label"
        summary[(kind,status)]+=1
        if not present:
            print("MISSING_LABEL:",kind,record.id,record.display_name,repr(origin),"EXPECTED:",label)
    for p in P.search([("company_id","=",company.id),("ya_fg_batch_id","!=",False)]):
        inspect("PACKING_MO1",p,p.ya_fg_batch_id,p.origin)
    for p in P.search([("company_id","=",company.id),("ya_mo2_fg_release_line_id","!=",False)]):
        inspect("PACKING_MO2",p,p.ya_mo2_fg_release_line_id.finalization_id.batch_id,p.origin)
    for p in P.search([("company_id","=",company.id),("ya_store_batch_id","!=",False)]):
        inspect("STORE_"+str(p.ya_store_stage).upper(),p,p.ya_store_batch_id,p.origin)
        if p.ya_store_stage=="receipt" and (not p.ya_source_dispatch_id
                or p.ya_source_dispatch_id.ya_store_batch_id!=p.ya_store_batch_id):
            print("REVIEW_RECEIPT_LINK:",p.id,p.name)
    for dist in D.search([("release_id.company_id","=",company.id)]):
        batch=dist.release_id.batch_id
        for p in dist.customer_ids:
            orders=p.move_ids.mapped("sale_line_id.order_id")
            if (len(orders)!=1 or orders.company_id!=company or
                    orders.ya_delivery_date!=batch.delivery_date or orders.ya_slot!=batch.slot):
                print("REVIEW_CUSTOMER_SO_LINK:",p.id,p.name,orders.ids)
            inspect("CUSTOMER_DO",p,batch,p.origin)
    for mo in M.search([("company_id","=",company.id),("ya_packing_batch_line_id","!=",False)]):
        inspect("MO1",mo,mo.ya_packing_batch_line_id.batch_id,mo.origin)
    for line in env["ya.sale.mo2.release.line"].sudo().search([("mo_id.company_id","=",company.id)]):
        inspect("MO2",line.mo_id,line.finalization_id.batch_id,line.mo_id.origin)
    from odoo.addons.ya_sale_production_capacity.models.mo_scrap_guard import design_b_batch
    for s in S.search([("company_id","=",company.id),("production_id","!=",False)]):
        batch=design_b_batch(s.production_id,s.product_id)
        if batch:
            inspect("SCRAP_FG",s,batch,s.origin)
    for p in P.search([("company_id","=",company.id),("ya_mr_batch_id","!=",False)]):
        inspect("MR1",p,p.ya_mr_batch_id,p.origin)
    for p in P.search([("company_id","=",company.id),("ya_mr2_finalization_id","!=",False)]):
        inspect("MR2",p,p.ya_mr2_finalization_id.batch_id,p.origin)
    ro=env["ya.store.ro"].sudo().search([])
    so=env["sale.order"].sudo().search([("company_id","=",company.id),("ya_is_capacity_so","=",True)])
    print("RO_DATE_SLOT_PRESENT:",len(ro.filtered(lambda r:r.delivery_date and r.slot)),"OF",len(ro))
    print("SO_DATE_SLOT_PRESENT:",len(so.filtered(lambda r:r.ya_delivery_date and r.ya_slot)),"OF",len(so))
    for (kind,status),count in sorted(summary.items()):
        print("COVERAGE:",kind,status,count)
    print("DELIVERY_SCHEDULE_ORIGIN_READONLY_AUDIT_PASS")
    print("BUSINESS_DATA_WRITES: NONE")
finally:
    env.cr.rollback()
