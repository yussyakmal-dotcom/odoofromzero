"""Inventory report source audit: issued MR decision + native transfer + MO consumption.
DEV SQL read-only. No recalculation of current BoM, no issue/validate/slot lock.
"""
import socket
from collections import Counter, defaultdict
from math import isfinite
from odoo.tools import float_compare

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
counts=Counter()
issues=[]
samples=[]
try:
    env.cr.execute("SHOW transaction_read_only")
    assert env.cr.fetchone()[0]=="on"
    print("MODE: SQL_READ_ONLY_INVENTORY_REPORTING")
    Batch=env["ya.packing.batch"].sudo()
    Decision=env["ya.mr.stage.decision"].sudo()
    Final=env["ya.sale.mo2.finalization"].sudo()
    Warehouse=env["stock.warehouse"].sudo()
    Product=env["product.product"].sudo()
    Picking=env["stock.picking"].sudo()
    def check(ok,msg):
        if not ok:
            raise ValueError(msg)
    def qty(move,field):
        p=move.product_id
        q=move.product_uom._compute_quantity(move[field],p.uom_id,round=False)
        check(isfinite(q) and q>=0,"invalid native quantity")
        return q
    batches=Batch.search([("ya_pp1_design_b_snapshot","!=",False)],order="delivery_date,slot,id")
    print("DESIGN_B_BATCHES:",len(batches))
    for batch in batches:
        try:
            pp1=batch._ya_pp1_frozen_facts()
            company=env["res.company"].sudo().browse(pp1["company_id"]).exists()
            check(len(company)==1,"invalid PP1 company")
            finals=Final.search([("batch_id","=",batch.id)])
            check(len(finals)<=1,"duplicate PP2")
            if finals:
                finals._ya_pp2_frozen_facts()
            stages=[("mr1",batch.line_ids.mapped("mo_id"))]
            if finals:
                stages.append(("mr2",finals.line_ids.mapped("mo_id")))
            for stage,mos in stages:
                decision=Decision.search([("batch_id","=",batch.id),("stage","=",stage)])
                check(len(decision)<=1,"duplicate MR decision")
                if stage=="mr1":
                    picks=Picking.search([("ya_mr_batch_id","=",batch.id)])
                else:
                    picks=Picking.search([("ya_mr2_finalization_id","=",finals.id)])
                    legacy=Picking.search([("ya_mo2_material_release_line_id","in",finals.line_ids.ids)])
                    if legacy:
                        counts["legacy_mr2_documents_excluded"]+=len(legacy)
                if not mos:
                    check(not decision and not picks,"MR without MO")
                    counts["stage_without_mo"]+=1
                    continue
                if not decision:
                    counts["unissued_or_historical_stages_excluded"]+=1
                    counts["unissued_or_historical_pickings"]+=len(picks)
                    print("COVERAGE_STAGE_WITHOUT_DECISION:",batch.name,stage,len(mos),picks.mapped("name"))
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
                all_raw={m.id:m for m in mos.mapped("move_raw_ids")}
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
                    for m in pick.move_ids:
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
                    for m in mo.move_raw_ids:
                        check(m.raw_material_production_id==mo and m.company_id==company,"raw move source mismatch")
                        if not m.scrap_id:
                            raw_by_key[(wh.id,m.product_id.id)].append(m)
                extra_keys=set(raw_by_key)-set(original)
                for k in sorted(extra_keys):
                    counts["extra_raw_material_keys"]+=1
                    print("COVERAGE_RAW_MATERIAL_OUTSIDE_ISSUED_MR:",batch.name,stage,k,
                        [(m.id,m.state,qty(m,"quantity") if m.state=="done" else None) for m in raw_by_key[k]])
                for (wid,pid),r in sorted(original.items()):
                    p=Product.browse(pid).exists()
                    wh=Warehouse.browse(wid).exists()
                    check(p and wh and wh.company_id==company and wid in mo_by_wh,"missing MR identity")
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
                    done_mos=env["mrp.production"].sudo().browse(sorted(relevant_mos))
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
                    info=dict(batch=batch.name,stage=stage.upper(),mode=decision.mode,
                        source=cdc.code,warehouse=wh.code,material=p.display_name,
                        uom=p.uom_id.name,gross=r["gross"],transfer=transfer,
                        sent=sent,used=used,
                        transfer_delta=sent-transfer if sent is not None else None,
                        consumption_delta=used-r["gross"] if used is not None else None,
                        picking=pick.name if pick and transfer else None,
                        mo_count=len(done_mos))
                    if len(samples)<8 or not transfer and counts["zero_transfer_rows"]<=3:
                        samples.append(info)
        except Exception as exc:
            issues.append((batch.id,str(exc)))
            print("SOURCE_REVIEW:",batch.name,type(exc).__name__,str(exc))
    print("INVENTORY_SOURCE_COUNTS:",dict(sorted(counts.items())))
    for sample in samples:
        print("INVENTORY_REPORT_SAMPLE:",sample)
    print("SOURCE_REVIEW_COUNT:",len(issues))
    print("COVERAGE: ISSUED_DESIGN_B_MR_ONLY; NO STOCK_BALANCE_OR_UNRELATED_MOVEMENTS")
    print("INVENTORY_SOURCE_REVIEW_REQUIRED" if issues or not counts["rows"] else "INVENTORY_SOURCE_AUDIT_PASS")
finally:
    env.cr.rollback()
    print("BUSINESS_DATA_WRITES: NONE")
