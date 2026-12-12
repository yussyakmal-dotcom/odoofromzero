"""Integrated RO report reader based on the PASS source audit; no native writes."""
from collections import Counter, defaultdict
from odoo import _
from odoo.exceptions import UserError
from odoo.tools import float_compare

def read_integrated_rows(env, actual):
    counts=Counter()
    rows=[]
    B=env["ya.packing.batch"]
    R=env["ya.final.packing.release"].sudo()
    D=env["ya.final.packing.distribution"].sudo()
    P=env["stock.picking"]
    W=env["stock.warehouse"]
    Product=env["product.product"]
    def check(condition, message):
        if not condition:
            raise ValueError(message)
    def demand_key(row):
        return (row["kind"],row["source_id"],row["line_id"],row["recipient_id"],row["product_id"])
    def add_unique(target,key,qty):
        check(type(qty) is int and qty>0,"invalid frozen demand")
        if key in target:
            check(target[key]==qty,"conflicting frozen package quantities")
        else:
            target[key]=qty
    def check_route(p, batch, company, store, source, dest, typ, stage):
        check(p.ya_store_stage==stage and p.ya_store_batch_id==batch and
              p.company_id==company and p.ya_store_warehouse_id==store and
              p.location_id==source and p.location_dest_id==dest and
              p.picking_type_id==typ,"native %s route mismatch"%stage)
    batches=B.search([("ya_pp1_design_b_snapshot","!=",False)],order="delivery_date,slot,id")
    for batch in batches:
        try:
            # Company and actor scope before reading frozen business facts.
            if batch.ya_pp1_design_b_snapshot.get("facts",{}).get("company_id")!=env.company.id:
                continue
            batch.check_access("read")
            facts=batch._ya_pp1_frozen_facts()
            company=env.company
            demand={}
            for r in facts["ordinary_ro_rows"]:
                k=("RO",r["ro_id"],r["line_id"],r["store_id"],r["product_id"])
                check(k not in demand,"duplicate ordinary RO demand")
                add_unique(demand,k,r["qty"])
            # One finished package demand per original source line, NOT per component.
            for r in facts["ro_package_kitchen_rows"]+facts["ro_package_pck_rows"]:
                add_unique(demand,("RO_PAKET",r["ro_id"],r["line_id"],r["store_id"],r["package_id"]),r["package_qty"])
            # Native RO identity/ACL is checked for every frozen source.
            for kind,model,line_model in (
                ("RO","ya.store.ro","ya.store.ro.line"),
                ("RO_PAKET","ya.package.store.ro","ya.package.store.ro.line")):
                keys=[k for k in demand if k[0]==kind]
                ro_ids={k[1] for k in keys}
                if ro_ids:
                    docs=env[model].browse(sorted(ro_ids)).exists()
                    check(set(docs.ids)==ro_ids,"missing RO source")
                    docs.check_access("read")
                    lines=env[line_model].browse(sorted({k[2] for k in keys})).exists()
                    check(set(lines.ids)=={k[2] for k in keys},"missing RO line")
                    lines.check_access("read")
            requested=defaultdict(int)
            kinds=defaultdict(set)
            for k,q in demand.items():
                requested[k[3:]]+=q
                kinds[k[3:]].add(k[0])
            rel=R.search([("batch_id","=",batch.id)])
            check(len(rel)<=1,"duplicate final release")
            allocated=None
            dist=D.browse()
            if rel:
                check(rel.company_id==company,"release company mismatch")
                evidence=rel.with_company(company)._verified_review()
                original={}
                for r in evidence["demand"]["recipient_rows"]:
                    if r["kind"] in ("RO","RO_PAKET"):
                        k=demand_key(r)
                        check(k not in original,"duplicate reviewed demand")
                        original[k]=r["qty"]
                check(original==demand,"PP1 demand differs from final review")
                approved={}
                for r in evidence["validated"]["rows"]:
                    if r["kind"] in ("RO","RO_PAKET"):
                        k=demand_key(r)
                        q=r["qty_allocated"]
                        check(k in demand and k not in approved and r["qty_requested"]==demand[k]
                              and type(q) is int and q>=0,"invalid approved RO row")
                        approved[k]=q
                check(set(approved)==set(demand),"approved RO membership differs")
                allocated=defaultdict(int)
                for k,q in approved.items():
                    allocated[k[3:]]+=q
                dist=D.search([("release_id","=",rel.id)])
                check(len(dist)<=1,"duplicate distribution")
            else:
                counts["batches_before_final_release"]+=1
            if rel and not dist:
                counts["batches_released_not_distributed"]+=1
            dispatches={}
            if dist:
                pck=W.search([("code","=","PCK"),("company_id","=",company.id)])
                check(len(pck)==1,"ambiguous PCK")
                for ident in dist.dispatch_ids.ids:
                    # Native picking/stock move data never read with sudo.
                    p=P.browse(ident)
                    p.check_access("read")
                    store=p.ya_store_warehouse_id
                    store.check_access("read")
                    check(store and store.company_id==company and store!=pck
                          and store.id not in dispatches and not p.ya_source_dispatch_id
                          and p.id not in dist.customer_ids.ids,"ambiguous store dispatch")
                    transit=p.location_dest_id
                    check(transit.usage=="transit" and transit.name=="Inter-warehouse transit"
                          and (not transit.company_id or transit.company_id==company),"invalid transit")
                    check_route(p,batch,company,store,pck.lot_stock_id,transit,pck.out_type_id,"dispatch")
                    linked_ids=P.sudo().search([("ya_source_dispatch_id","=",p.id)]).ids
                    check(len(linked_ids)<=1,"duplicate receipt")
                    linked=P.browse(linked_ids)
                    if linked:
                        linked.check_access("read")
                    if linked:
                        check_route(linked,batch,company,store,transit,store.lot_stock_id,store.in_type_id,"receipt")
                    check(not linked or linked.state!="done" or p.state=="done","receipt Done before dispatch")
                    check(p.state!="done" or bool(linked),"Done dispatch missing receipt")
                    sent=actual(p) if p.state=="done" else {}
                    received=actual(linked) if linked and linked.state=="done" else {}
                    if linked and linked.state=="done":
                        check(p.date_done and linked.date_done and p.date_done<=linked.date_done,"invalid Done chronology")
                    for pid,q in sent.items():
                        prod=Product.browse(pid)
                        check((store.id,pid) in requested and
                              float_compare(q,allocated.get((store.id,pid),0),precision_rounding=prod.uom_id.rounding)<=0,
                              "shipment without approved demand")
                    for pid,q in received.items():
                        check(pid in sent and float_compare(q,sent[pid],precision_rounding=Product.browse(pid).uom_id.rounding)<=0,
                              "receipt exceeds shipment")
                    dispatches[store.id]=(p,linked,sent,received)
            for (wid,pid),qty_ro in sorted(requested.items()):
                product=Product.browse(pid).exists()
                store=W.browse(wid).exists()
                check(product and store and store.company_id==company,"invalid frozen product/store")
                product.check_access("read")
                store.check_access("read")
                qty_alloc=allocated.get((wid,pid),0) if allocated is not None else None
                p,receipt,sent,received=dispatches.get(wid,(P.browse(),P.browse(),{},{}))
                qty_sent=qty_received=None
                if not rel:
                    status="BELUM_ALOKASI"
                elif not dist:
                    status="BELUM_TERBIT_DO"
                elif not qty_alloc:
                    # A finalized zero allocation is a real unfulfilled RO,
                    # not an in-transit discrepancy.
                    check(not sent.get(pid) and not received.get(pid),"zero allocation with actual movement")
                    qty_sent=qty_received=0
                    p,receipt=P.browse(),P.browse()
                    status="TIDAK_DIALOKASIKAN"
                else:
                    check(bool(p),"positive approved allocation missing DO")
                    if p.state=="cancel":
                        status="DO_BATAL"
                    elif p.state!="done":
                        status="BELUM_KIRIM"
                    else:
                        qty_sent=sent.get(pid,0)
                        if receipt.state=="cancel":
                            status="RECEIPT_BATAL"
                        elif receipt.state!="done":
                            status="BELUM_TERIMA"
                        else:
                            qty_received=received.get(pid,0)
                            status="SELESAI"
                delta_ro=qty_sent-qty_ro if qty_sent is not None else None
                delta_distribution=qty_received-qty_sent if qty_received is not None and qty_sent is not None else None
                counts["status_"+status]+=1
                counts["rows"]+=1
                if "RO_PAKET" in kinds[(wid,pid)]:
                    counts["package_rows"]+=1
                if delta_ro is not None and delta_ro<0:
                    counts["shipping_shortage_rows"]+=1
                if delta_ro is not None and delta_ro>0:
                    counts["shipping_surplus_rows"]+=1
                if delta_distribution is not None and delta_distribution<0:
                    counts["receipt_difference_rows"]+=1
                rows.append(dict(company_id=company.id, delivery_date=batch.delivery_date,
                    slot=batch.slot, store_id=wid, product_id=pid, uom_id=product.uom_id.id,
                    qty_ro=qty_ro, qty_allocated=qty_alloc or 0,
                    allocation_known=qty_alloc is not None,
                    qty_sent=qty_sent or 0, sent_known=qty_sent is not None,
                    qty_received=qty_received or 0, received_known=qty_received is not None,
                    delta_ro=delta_ro or 0, delta_distribution=delta_distribution or 0,
                    qty_difference=-(delta_distribution or 0), report_status=status,
                    dispatch_id=p.id or False, receipt_id=receipt.id or False,
                    dispatch_done_at=p.date_done if p and p.state=="done" else False,
                    receipt_done_at=receipt.date_done if receipt and receipt.state=="done" else False))
        except ValueError as exc:
            raise UserError(_("Integritas sumber RO tidak valid untuk batch %s: %s") % (batch.name, str(exc))) from exc
    return rows, dict(counts)
