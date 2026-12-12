"""Issued MR material report, using immutable decisions and native actor reads."""
from collections import Counter, defaultdict
from math import isfinite
from odoo import _
from odoo.exceptions import UserError
from odoo.tools import float_compare

def read_inventory_rows(env):
    counts=Counter()
    rows=[]
    Batch=env["ya.packing.batch"]
    Decision=env["ya.mr.stage.decision"].sudo()
    Final=env["ya.sale.mo2.finalization"].sudo()
    Warehouse=env["stock.warehouse"]
    Product=env["product.product"]
    Picking=env["stock.picking"]
    def check(ok,msg):
        if not ok:
            raise ValueError(msg)
    def qty(move,field):
        p=move.product_id
        q=move.product_uom._compute_quantity(move[field],p.uom_id,round=False)
        check(isfinite(q) and q>=0,"invalid native quantity")
        return q
    batches=Batch.search([("ya_pp1_design_b_snapshot","!=",False)],order="delivery_date,slot,id")
    for batch in batches:
        try:
            if batch.ya_pp1_design_b_snapshot.get("facts",{}).get("company_id")!=env.company.id:
                continue
            batch.check_access("read")
            pp1=batch._ya_pp1_frozen_facts()
            company=env.company
            finals=Final.search([("batch_id","=",batch.id)])
            check(len(finals)<=1,"duplicate PP2")
            if finals:
                finals._ya_pp2_frozen_facts()
            stages=[("mr1",batch.line_ids.mapped("mo_id"))]
            if finals:
                stages.append(("mr2",finals.line_ids.mapped("mo_id")))
            for stage,linked_mos in stages:
                mos=env["mrp.production"].browse(linked_mos.ids)
                mos.check_access("read")
                decision=Decision.search([("batch_id","=",batch.id),("stage","=",stage)])
                check(len(decision)<=1,"duplicate MR decision")
                if stage=="mr1":
                    picks=Picking.browse(Picking.sudo().search([("ya_mr_batch_id","=",batch.id)]).ids)
                else:
                    picks=Picking.browse(Picking.sudo().search([("ya_mr2_finalization_id","=",finals.id)]).ids)
                    legacy=Picking.sudo().search([("ya_mo2_material_release_line_id","in",finals.line_ids.ids)])
                    if legacy:
                        counts["legacy_mr2_documents_excluded"]+=len(legacy)
                picks.check_access("read")
                if not mos:
                    check(not decision and not picks,"MR without MO")
                    counts["stage_without_mo"]+=1
                    continue
                if not decision:
                    counts["unissued_or_historical_stages_excluded"]+=1
                    counts["unissued_or_historical_pickings"]+=len(picks)
                    continue
                facts=decision.facts or {}
                check(facts.get("batch_id")==batch.id and facts.get("company_id")==company.id
                    and facts.get("delivery_date")==str(batch.delivery_date)
                    and facts.get("slot")==batch.slot and facts.get("stage")==stage
                    and facts.get("mode")==decision.mode and decision.mode in ("full","shortage")
                    and set(facts.get("mo_ids",[]))==set(mos.ids)
                    and facts.get("final_id")== (finals.id if stage=="mr2" else False),
                    "MR frozen identity mismatch")
                cdc=Warehouse.search([("code","=","CDC"),("company_id","=",company.id)])
                check(len(cdc)==1,"CDC missing/ambiguous")
                original={}
                raw=env["stock.move"].browse(mos.sudo().mapped("move_raw_ids").ids)
                raw.check_access("read")
                all_raw={m.id:m for m in raw}
                frozen_raw=set()
                for r in facts["rows"]:
                    k=(r["warehouse_id"],r["product_id"])
                    gross=r["gross"]
                    transfer=r["transfer"]
                    check(k not in original and isfinite(gross) and isfinite(transfer)
                          and gross>0 and 0<=transfer<=gross+1e-7,"invalid MR row")
                    original[k]=r
                    for ident in r["own_move_ids"]:
                        check(ident not in frozen_raw and ident in all_raw,"missing/duplicate frozen raw move")
                        m=all_raw[ident]
                        check(m.product_id.id==k[1]
                              and m.raw_material_production_id in mos
                              and m.raw_material_production_id.picking_type_id.warehouse_id.id==k[0],
                              "frozen raw move identity mismatch")
                        frozen_raw.add(ident)
                check(bool(original),"empty issued MR")
                counts["issued_stages"]+=1
                counts["mode_"+decision.mode]+=1
                expected_wh={w for (w,p),r in original.items() if r["transfer"]>0}
                by_wh={}
                sent_by_wh={}
                for pick in picks:
                    wh=pick.ya_mr_kitchen_id if stage=="mr1" else pick.ya_mr2_kitchen_id
                    check(wh and wh.id not in by_wh and wh.id in expected_wh
                          and pick.company_id==company and wh.company_id==company
                          and pick.location_id==cdc.lot_stock_id
                          and pick.location_dest_id==wh.lot_stock_id
                          and pick.picking_type_id==cdc.int_type_id,"MR transfer route mismatch")
                    by_wh[wh.id]=pick
                    amounts=defaultdict(float)
                    native_moves=env["stock.move"].browse(pick.sudo().move_ids.ids)
                    native_moves.check_access("read")
                    for m in native_moves:
                        check(m.picking_id==pick and m.company_id==company
                              and m.location_id==pick.location_id
                              and m.location_dest_id==pick.location_dest_id,"MR move route mismatch")
                        if m.scrap_id:
                            continue
                        k=(wh.id,m.product_id.id)
                        check(k in original and original[k]["transfer"]>0,"MR move outside issued demand")
                        if pick.state=="done" and m.state!="cancel":
                            check(m.state=="done","nonfinal move on Done picking")
                            amounts[m.product_id.id]+=qty(m,"quantity")
                    if stage=="mr2":
                        issued=pick.ya_mr2_issued_demand or {}
                        check(issued.get("decision_id")==decision.id and issued.get("mode")==decision.mode,
                              "MR2 issued evidence mismatch")
                    sent_by_wh[wh.id]=dict(amounts)
                    counts["transfer_"+pick.state]+=1
                check(set(by_wh)==expected_wh,"missing issued transfer")
                raw_by_key=defaultdict(list)
                mo_by_wh=defaultdict(list)
                for mo in mos:
                    wh=mo.picking_type_id.warehouse_id
                    check(wh and wh.company_id==company and mo.company_id==company,"MO company/warehouse mismatch")
                    mo_by_wh[wh.id].append(mo)
                    wh.check_access("read")
                    for m in raw.filtered(lambda m:m.raw_material_production_id==mo):
                        check(m.raw_material_production_id==mo and m.company_id==company,"raw move source mismatch")
                        if not m.scrap_id:
                            raw_by_key[(wh.id,m.product_id.id)].append(m)
                extra_keys=set(raw_by_key)-set(original)
                # Do not silently omit an actual material outside frozen MR.
                check(not extra_keys,"raw material outside issued MR; review batch")
                for (wid,pid),r in sorted(original.items()):
                    p=Product.browse(pid).exists()
                    wh=Warehouse.browse(wid).exists()
                    check(p and wh and wh.company_id==company and wid in mo_by_wh,"missing MR identity")
                    p.check_access("read")
                    wh.check_access("read")
                    pick=by_wh.get(wid)
                    transfer=r["transfer"]
                    sent=None
                    if not transfer:
                        sent=0.0
                    elif pick.state=="done":
                        sent=sent_by_wh[wid].get(pid,0.0)
                    used_moves=raw_by_key.get((wid,pid),[])
                    # Only final actual consumption, not picked/reserved quantity.
                    relevant_mos={m.raw_material_production_id.id for m in used_moves}
                    relevant_mos.update(all_raw[i].raw_material_production_id.id for i in r["own_move_ids"])
                    done_mos=env["mrp.production"].browse(sorted(relevant_mos))
                    done_mos.check_access("read")
                    used=None
                    if done_mos and all(m.state=="done" for m in done_mos):
                        check(all(m.state in ("done","cancel") for m in used_moves),"unfinished raw move on Done MO")
                        used=sum(qty(m,"quantity") for m in used_moves if m.state=="done")
                    counts["rows"]+=1
                    counts["consumption_known" if used is not None else "consumption_pending"]+=1
                    counts["transfer_known" if sent is not None else "transfer_pending"]+=1
                    if not transfer:
                        counts["zero_transfer_rows"]+=1
                    if sent is not None and float_compare(sent,transfer,precision_rounding=p.uom_id.rounding)!=0:
                        counts["transfer_difference_rows"]+=1
                    transfer_status=("zero" if not transfer else
                        "done" if pick.state=="done" else
                        "cancel" if pick.state=="cancel" else "pending")
                    consumption_status=("done" if used is not None else
                        "review" if any(m.state=="cancel" for m in done_mos) else "pending")
                    if transfer and pick.state=="cancel":
                        status="review"
                    elif consumption_status=="review":
                        status="review"
                    elif sent is None:
                        status="transfer_pending"
                    elif used is None:
                        status="consumption_pending"
                    else:
                        status="done"
                    rows.append(dict(company_id=company.id, batch_id=batch.id,
                        delivery_date=batch.delivery_date, slot=batch.slot,
                        stage=stage, mode=decision.mode, source_id=cdc.id, warehouse_id=wid,
                        product_id=pid, uom_id=p.uom_id.id, qty_required=r["gross"],
                        qty_requested=transfer, qty_transferred=sent or 0.0,
                        qty_consumed=used or 0.0, transfer_known=sent is not None,
                        consumption_known=used is not None,
                        delta_transfer=(sent-transfer) if sent is not None else 0.0,
                        delta_consumption=(used-r["gross"]) if used is not None else 0.0,
                        transfer_status=transfer_status, consumption_status=consumption_status,
                        report_status=status, picking_id=pick.id if pick and transfer else False,
                        mo_ids=[(6,0,done_mos.ids)]))
        except ValueError as exc:
            raise UserError(_("Integritas sumber material tidak valid pada batch %s: %s") % (batch.name,str(exc))) from exc
    return rows, dict(counts)
