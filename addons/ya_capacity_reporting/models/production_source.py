"""Historical production reporting; no native writes or current stock gates."""
from collections import Counter, defaultdict
from odoo import _
from odoo.exceptions import UserError
from odoo.addons.ya_sale_production_capacity.models.pp1_native_sources import require, whole, PP1SourceError
from odoo.addons.ya_sale_production_capacity.models.mo_scrap_native_source import read_mo_scrap_proof
from odoo.addons.ya_sale_production_capacity.models.final_packing_supply import read_fg_picking_receipt

def read_production_rows(env):
    counts=Counter()
    rows=[]
    B=env["ya.packing.batch"]
    F=env["ya.sale.mo2.finalization"].sudo()
    P=env["stock.picking"]
    W=env["stock.warehouse"]
    S=env["stock.scrap"]
    batches=B.search([("ya_pp1_design_b_snapshot","!=",False)],order="delivery_date,slot,id")
    seen_mos=set()
    seen_scraps=set()
    seen_picks=set()
    for batch in batches:
        try:
            if batch.ya_pp1_design_b_snapshot.get("facts",{}).get("company_id")!=env.company.id:
                continue
            batch.check_access("read")
            pp1=batch._ya_pp1_frozen_facts()
            company=env.company
            pck=W.search([("code","=","PCK"),("company_id","=",company.id)])
            require(len(pck)==1,"missing/ambiguous Packing")
            f=F.search([("batch_id","=",batch.id)])
            require(len(f)<=1,"duplicate PP2")
            pp2=f._ya_pp2_frozen_facts() if f else None
            if not pp2:
                counts["batches_before_pp2"]+=1
            waves=[("MO1",batch.line_ids,pp1["sku_forecasts"],"forecast_mo1_qty")]
            if f:
                waves.append(("MO2",f.line_ids,pp2["sku_forecasts"],"mo2_increment_due_to_so_only"))
            linked1=P.browse(P.sudo().search([("ya_fg_batch_id","=",batch.id)]).ids)
            linked2=P.browse(P.sudo().search([("ya_mo2_fg_release_line_id","in",f.line_ids.ids)]).ids) if f else P.browse()
            all_picks=linked1|linked2
            all_picks.check_access("read")
            require(not seen_picks.intersection(all_picks.ids),"duplicate handoff across batches")
            seen_picks.update(all_picks.ids)
            require(not all_picks or bool(pp2),"handoff before PP2")
            cache={}
            expected_receipts=defaultdict(dict)
            pick_for_mo={}
            batch_rows=[]
            for wave,lines,forecasts,qkey in waves:
                facts={r["product_id"]:r for r in forecasts}
                require(len(facts)==len(forecasts),"duplicate frozen SKU")
                expected={pid for pid,r in facts.items() if r[qkey]>0}
                require(len(lines)==len(expected) and set(lines.mapped("product_id").ids)==expected,
                        "frozen MO wave membership mismatch")
                for line in lines:
                    mo=env["mrp.production"].browse(line.mo_id.id)
                    mo.check_access("read")
                    prod=mo.product_id
                    prod.check_access("read")
                    require(prod.id==line.product_id.id,"MO product link mismatch")
                    fact=facts[prod.id]
                    plan=whole(fact[qkey],mo.id)
                    route=fact["kitchen_route"]
                    wh=mo.picking_type_id.warehouse_id
                    wh.check_access("read")
                    require(mo and mo.id not in seen_mos and plan>0 and mo.product_id==prod
                            and mo.company_id==company and wh.company_id==company and wh!=pck
                            and mo.bom_id.id==fact["bom_id"]
                            and mo.picking_type_id.id==route["picking_type_id"]
                            and wh.id==route["warehouse_id"]
                            and mo.location_src_id.id==route["source_id"]
                            and mo.location_dest_id.id==route["destination_id"]
                            and mo.location_dest_id==wh.lot_stock_id
                            and whole(mo.product_uom_id._compute_quantity(mo.product_qty,prod.uom_id,round=False),mo.id)==plan,
                            "native MO plan or route differs from frozen release")
                    seen_mos.add(mo.id)
                    if wave=="MO1":
                        require(mo.ya_packing_batch_line_id==line,"MO1 linkage mismatch")
                        if pp2:
                            same=[r for r in pp2["sku_forecasts"] if r["product_id"]==prod.id]
                            require(len(same)==1 and same[0]["mo1_id"]==mo.id and same[0]["preexisting_mo1_qty"]==plan,
                                    "PP2 changed MO1 frozen plan")
                        pick=linked1.filtered(lambda p:p.ya_fg_kitchen_id==wh)
                        require(not pick or not pick.ya_mo2_fg_release_line_id,"mixed handoff identity")
                    else:
                        require(line.qty_mo2==plan and not mo.ya_packing_batch_line_id,"MO2 linkage mismatch")
                        pick=linked2.filtered(lambda p:p.ya_mo2_fg_release_line_id==line)
                        require(not pick or not pick.ya_fg_batch_id,"mixed handoff identity")
                    require(len(pick)<=1,"duplicate FG handoff")
                    if pick:
                        require(pick.company_id==company and pick.location_id==wh.lot_stock_id
                                and pick.location_dest_id==pck.lot_stock_id
                                and pick.picking_type_id==wh.int_type_id,"FG handoff route mismatch")
                        pick_for_mo[mo.id]=pick.id
                    done_pick=pick if pick and pick.state=="done" else P.browse()
                    actual=scrap=net=received=pck_loss=None
                    scraps=S.browse()
                    status="MO_BATAL" if mo.state=="cancel" else "BELUM_PRODUKSI"
                    if mo.state=="done":
                        # Separate gross output from a pending draft scrap. A draft
                        # is not a posted loss and cannot finalize net entitlement.
                        # Existing historical proof helpers use sudo internally.
                        # Check every native source record under the actor first.
                        finished=env["stock.move"].browse(mo.sudo().move_finished_ids.ids).filtered(lambda m:m.product_id==prod)
                        finished.check_access("read")
                        env["stock.move.line"].browse(finished.sudo().move_line_ids.ids).check_access("read")
                        scraps=S.browse(S.sudo().search([("production_id","=",mo.id),("product_id","=",prod.id)]).ids)
                        scraps.check_access("read")
                        scrap_moves=env["stock.move"].browse(scraps.sudo().move_ids.ids)
                        scrap_moves.check_access("read")
                        env["stock.move.line"].browse(scrap_moves.sudo().move_line_ids.ids).check_access("read")
                        env["stock.move"].browse(env["stock.move"].sudo().search([
                            ("production_id","=",mo.id),("product_id","=",prod.id),
                            ("scrap_id","!=",False),("state","=","done")]).ids).check_access("read")
                        if done_pick:
                            pm=env["stock.move"].browse(done_pick.sudo().move_ids.ids)
                            pm.check_access("read")
                            env["stock.move.line"].browse(pm.sudo().move_line_ids.ids).check_access("read")
                            S.browse(pm.sudo().scrap_id.ids).check_access("read")
                        require(bool(finished) and all(m.state=="done" and not m.scrap_id
                                and m.production_id==mo and m.company_id==company
                                and m.location_dest_id==wh.lot_stock_id for m in finished),"invalid finished moves")
                        actual=whole(sum(m.product_uom._compute_quantity(m.quantity,prod.uom_id,round=False)
                                         for m in finished),mo.id)
                        require(actual>0,"Done MO without positive output")
                        drafts=scraps.filtered(lambda s:s.state=="draft")
                        if drafts:
                            require(not pick,"draft FG scrap with existing handoff")
                            counts["pending_scrap_rows"]+=1
                            status="REVIEW_SCRAP"
                        else:
                            proof=read_mo_scrap_proof(mo,plan,done_pick)
                            require(proof["finished"]==actual,"gross output proof mismatch")
                            scrap=proof["scrapped"]
                            net=proof["net_entitlement"]
                            for sid,mid,q in proof["kitchen_scrap_proofs"]:
                                require(sid not in seen_scraps,"duplicate kitchen scrap")
                                seen_scraps.add(sid)
                            if done_pick:
                                if pick.id not in cache:
                                    cache[pick.id]=read_fg_picking_receipt(pick,wh,pck.lot_stock_id,company)
                                quantities,losses,evidence=cache[pick.id]
                                received=quantities.get(prod.id,0)
                                pck_loss=losses.get(prod.id,0)
                                require(received==net,"historical receipt differs from net MO output")
                                if net:
                                    require(prod.id not in expected_receipts[pick.id],"duplicate receipt allocation")
                                    expected_receipts[pick.id][prod.id]=net
                                status="SELESAI" if net else "NETTO_NOL"
                            elif not net:
                                require(not pick or wave=="MO1","unexpected zero-net MO2 picking")
                                # zero entitlement, not a completed batch or a fake receipt
                                received=0
                                status="NETTO_NOL"
                            elif pick and pick.state=="cancel":
                                status="TRANSFER_BATAL"
                            else:
                                status="BELUM_PACKING"
                        counts["gross_known"]+=1
                    else:
                        require(not pick,"handoff exists before MO Done")
                    if actual is not None:
                        variance=actual-plan
                        counts["yield_under" if variance<0 else "yield_over" if variance>0 else "yield_equal"]+=1
                    else:
                        variance=None
                    counts["rows"]+=1
                    counts[wave]+=1
                    counts["status_"+status]+=1
                    counts["receipt_known" if received is not None else "receipt_pending"]+=1
                    if scrap:
                        counts["kitchen_scrap_rows"]+=1
                    if pck_loss:
                        counts["pck_loss_rows"]+=1
                    batch_rows.append(dict(company_id=company.id,batch_id=batch.id,
                        delivery_date=batch.delivery_date,slot=batch.slot,stage=wave.lower(),
                        warehouse_id=wh.id,product_id=prod.id,uom_id=prod.uom_id.id,mo_id=mo.id,
                        qty_plan=plan,qty_actual=actual or 0,delta_yield=variance or 0,
                        qty_scrap=scrap or 0,qty_net=net or 0,qty_received=received or 0,
                        actual_known=actual is not None,net_known=net is not None,
                        receipt_known=received is not None,report_status=status,
                        picking_id=pick.id if pick and net!=0 else False,
                        scrap_ids=[(6,0,scraps.filtered(lambda s:s.location_id==wh.lot_stock_id).ids)]))
            require(set(pick_for_mo.values())==set(all_picks.ids),"orphan FG transfer")
            for pick in all_picks.filtered(lambda p:p.state=="done"):
                require(pick.id in cache and cache[pick.id][0]==expected_receipts[pick.id],
                        "unreconciled incoming PCK move membership")
            if all_picks:
                require(all(r["actual_known"] for r in batch_rows),"partial batch handoff before all MO Done")
            rows.extend(batch_rows)
        except PP1SourceError as exc:
            raise UserError(_("Integritas sumber produksi tidak valid pada batch %s: %s") % (batch.name,str(exc))) from exc
    return rows,dict(counts)
