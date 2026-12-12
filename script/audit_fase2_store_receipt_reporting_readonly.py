"""DEV SQL read-only audit of approved Fase2 store dispatch/receipt reporting.
No stock changes, no slot locks, no review/release, no report records created.
"""
import socket
from collections import Counter, defaultdict
from math import isfinite
from odoo.tools import float_compare
from odoo.addons.ya_sale_production_capacity.models.final_packing_proposal_rules import source_digest

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
try:
    env.cr.execute("SHOW transaction_read_only")
    assert env.cr.fetchone()[0]=="on"
    print("MODE: SQL_READ_ONLY_FASE2_STORE_RECEIPT_REPORT_SOURCE")
    D=env["ya.final.packing.distribution"].sudo()
    P=env["stock.picking"].sudo()
    W=env["stock.warehouse"].sudo()
    counts=Counter()
    problems=[]
    approved=set()
    customers=set()
    def issue(doc,reason):
        problems.append((doc,reason))
        print("SOURCE_REVIEW:",doc,reason)
    def actual(picking):
        quantities=defaultdict(float)
        for m in picking.move_ids:
            if m.state=="cancel":
                continue
            if m.state!="done":
                raise ValueError("non-Done move on Done picking: %s"%m.id)
            if m.scrap_id:
                # A distinct native scrap movement is not shipped/received.
                counts["excluded_scrap_moves"]+=1
                continue
            if (m.picking_id!=picking or m.company_id!=picking.company_id
                    or m.location_id!=picking.location_id
                    or m.location_dest_id!=picking.location_dest_id):
                raise ValueError("unexpected movement identity/route: %s"%m.id)
            qty=m.product_uom._compute_quantity(m.quantity,m.product_id.uom_id,round=False)
            if not isfinite(qty) or qty<0:
                raise ValueError("invalid actual quantity: %s"%m.id)
            quantities[m.product_id.id]+=qty
        return dict(quantities)
    distributions=D.search([],order="id")
    print("APPROVED_DISTRIBUTIONS:",len(distributions))
    for d in distributions:
        rel=d.release_id
        batch=rel.batch_id
        review=rel.review_id
        company=rel.company_id
        evidence=review.evidence or {}
        for customer in d.customer_ids:
            if customer.id in customers:
                issue(customer.name,"duplicate customer DO membership")
            customers.add(customer.id)
        valid_release=(company and batch and batch.delivery_date and batch.slot in ("S1","S2","S3")
            and review.batch_id==batch and review.company_id==company
            and review.evidence_digest==rel.evidence_digest
            and source_digest(evidence)==review.evidence_digest
            and "demand" in evidence and source_digest(evidence["demand"])==review.source_digest)
        pck=W.search([("code","=","PCK"),("company_id","=",company.id)]) if company else W.browse([])
        for dispatch in d.dispatch_ids:
            counts["approved_dispatch"]+=1
            if dispatch.id in approved:
                issue(dispatch.name,"duplicate dispatch membership")
                continue
            approved.add(dispatch.id)
            store=dispatch.ya_store_warehouse_id
            if (not valid_release or len(pck)!=1 or not store or store==pck
                    or store.company_id!=company or dispatch.company_id!=company
                    or dispatch.ya_store_batch_id!=batch or dispatch.ya_store_stage!="dispatch"
                    or dispatch.ya_source_dispatch_id or dispatch.picking_type_id!=pck.out_type_id
                    or dispatch.location_id!=pck.lot_stock_id
                    or dispatch.location_dest_id.usage!="transit"
                    or dispatch.location_dest_id.name!="Inter-warehouse transit"
                    or dispatch.location_dest_id.company_id not in (env["res.company"],company)):
                issue(dispatch.name,"dispatch identity/release/route mismatch")
                continue
            receipts=P.search([("ya_source_dispatch_id","=",dispatch.id)])
            if len(receipts)>1:
                issue(dispatch.name,"multiple linked receipts")
                continue
            receipt=receipts
            if receipt and (receipt.ya_store_stage!="receipt" or receipt.company_id!=company
                    or receipt.ya_store_batch_id!=batch or receipt.ya_store_warehouse_id!=store
                    or receipt.picking_type_id!=store.in_type_id
                    or receipt.location_id!=dispatch.location_dest_id
                    or receipt.location_dest_id!=store.lot_stock_id):
                issue(dispatch.name,"receipt identity/route mismatch")
                continue
            if dispatch.state!="done":
                counts["dispatch_not_done"]+=1
                if receipt and receipt.state=="done":
                    issue(dispatch.name,"receipt Done before dispatch Done")
                continue
            if not receipt:
                counts["receipt_missing"]+=1
                issue(dispatch.name,"Done dispatch without linked receipt")
                continue
            if receipt.state!="done":
                counts["receipt_cancelled" if receipt.state=="cancel" else "receipt_pending"]+=1
                print("NOT_FINAL:",batch.name,store.code,dispatch.name,receipt.name,receipt.state)
                continue
            if not dispatch.date_done or not receipt.date_done or receipt.date_done<dispatch.date_done:
                issue(dispatch.name,"invalid actual Done chronology")
                continue
            try:
                sent=actual(dispatch)
                received=actual(receipt)
            except ValueError as exc:
                issue(dispatch.name,str(exc))
                continue
            if not any(q>0 for q in sent.values()):
                issue(dispatch.name,"no positive native shipped quantity")
                continue
            counts["completed_pairs"]+=1
            for pid in sorted(set(sent)|set(received)):
                product=env["product.product"].sudo().browse(pid)
                a,b=sent.get(pid,0.0),received.get(pid,0.0)
                cmp=float_compare(a,b,precision_rounding=product.uom_id.rounding)
                counts["completed_sku_rows"]+=1
                if cmp==0:
                    counts["exact_match_rows"]+=1
                elif cmp<0:
                    counts["over_received_rows"]+=1
                    issue(dispatch.name,"receipt exceeds shipment: %s %s/%s"%(product.default_code,a,b))
                else:
                    counts["short_receipt_rows"]+=1
                    print("CONFIRMED_DIFFERENCE:",str(batch.delivery_date),batch.slot,store.code,
                        product.default_code,product.uom_id.name,"KIRIM",a,"TERIMA",b,
                        "SELISIH",a-b,"DO",dispatch.name,"RECEIPT",receipt.name,
                        "DONE_AT",str(dispatch.date_done),str(receipt.date_done))
    for ident in sorted(approved & customers):
        issue(ident,"dispatch also classified as customer DO")
    legacy=P.search([("ya_store_stage","=","dispatch"),("id","not in",list(approved))])
    print("UNAPPROVED_OR_LEGACY_DISPATCH_EXCLUDED:",len(legacy))
    orphan=P.search([("ya_store_stage","=","receipt"),("ya_source_dispatch_id","=",False)])
    print("UNLINKED_RECEIPTS_EXCLUDED:",len(orphan))
    print("CUSTOMER_DO_EXCLUDED:",len(customers))
    print("REPORT_SOURCE_COUNTS:",dict(sorted(counts.items())))
    print("SOURCE_REVIEW_COUNT:",len(problems))
    if problems:
        print("REPORT_SOURCE_REVIEW_REQUIRED")
    else:
        print("STORE_RECEIPT_REPORT_SOURCE_AUDIT_PASS")
    if not counts["short_receipt_rows"]:
        print("NO_EXISTING_CONFIRMED_SHORT_RECEIPT_SAMPLE; ROLLBACK_FIXTURE_NEEDED")
finally:
    env.cr.rollback()
    print("BUSINESS_DATA_WRITES: NONE")
