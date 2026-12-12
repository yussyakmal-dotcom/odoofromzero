"""Pilot mixed recipe/actual packaging on existing DEV test MO. No schema/install.
Native explicit consumption proof, NOT final automatic BoM configuration.
Every transaction is rolled back; no quant injection, no forced validation.
"""
import socket
from collections import defaultdict
from odoo.exceptions import UserError

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
env.cr.rollback()
env.invalidate_all(flush=False)
MO=env["mrp.production"].sudo()
mo=MO.search([("id","=",242),("name","=","PST/MO/00054"),("product_id.default_code","=","12379")])
assert len(mo)==1 and mo.state in ("confirmed","progress","to_close"), "STOP_MO_NOT_ELIGIBLE"
assert mo.product_qty==80 and mo.qty_produced==0 and mo.product_uom_id==mo.product_id.uom_id
assert mo.company_id==env.company and mo.consumption=="warning"
assert not mo.workorder_ids and not mo.move_byproduct_ids
batch=mo.ya_packing_batch_line_id.batch_id
assert batch and batch.ya_pp1_design_b_snapshot and batch.state=="production_ok"
final=env["ya.sale.mo2.finalization"].sudo().search([("batch_id","=",batch.id)])
assert len(final)==1 and final.ya_pp2_design_b_snapshot
assert not batch.ya_fg_transfer_ids and not final.line_ids.ya_mo2_fg_picking_ids and not batch.ya_store_delivery_ids
pp1=batch._ya_pp1_frozen_facts()
pp2=final._ya_pp2_frozen_facts()
raw=mo.move_raw_ids
assert len(raw)==10 and all(m.state not in ("done","cancel") and m.bom_line_id and m.product_id.tracking=="none" for m in raw)
assert set(raw.mapped("bom_line_id").ids)==set(range(9234,9244)), "STOP_BOM_CHANGED"
actual_ids={9242,9243}
assert {m.product_id.default_code for m in raw if m.bom_line_id.id in actual_ids}=={"11396","10641"}
plan={m.id:m.product_uom_qty for m in raw}
kitchen=mo.location_src_id
assert mo.location_dest_id==kitchen and all(m.location_id==kitchen for m in raw)
assert kitchen.usage=="internal"
company=mo.company_id
products=raw.product_id|mo.product_id
quant_domain=[("company_id","=",company.id),("product_id","in",products.ids)]
def snapshot():
    env.flush_all()
    env.cr.execute("""SELECT id,product_id,location_id,quantity,reserved_quantity
        FROM stock_quant WHERE company_id=%s AND product_id=ANY(%s) ORDER BY id""",
        [company.id,products.ids])
    quants=env.cr.fetchall()
    env.cr.execute("""SELECT id,state,quantity,product_uom_qty,picked,value,price_unit
        FROM stock_move WHERE id=ANY(%s) ORDER BY id""",[(raw|mo.move_finished_ids).ids])
    moves=env.cr.fetchall()
    return (quants,moves,mo.state,mo.product_qty,mo.qty_producing,
        mo.product_id.with_company(company).standard_price)
baseline=snapshot()
def totals(moves,qty_by_id=None):
    result=defaultdict(float)
    for m in moves:
        q=m.quantity if qty_by_id is None else qty_by_id[m.id]
        result[m.product_id.id]+=m.product_uom._compute_quantity(q,m.product_id.uom_id,round=False)
    return result
def stock(pid,location):
    qs=env["stock.quant"].sudo().search([("company_id","=",company.id),("product_id","=",pid),("location_id","=",location.id)])
    return (sum(qs.mapped("quantity")),sum(qs.mapped("reserved_quantity")))
def target_qty(m,output):
    if m.bom_line_id.id in actual_ids:
        return m.product_uom.round(plan[m.id]*output/80)
    return plan[m.id]
def apply_pilot(output):
    mo.write({"qty_producing":output})
    mo._set_qty_producing()
    for m in raw:
        m.write({"quantity":target_qty(m,output),"picked":True})
    assert mo.product_qty==80
    assert all(m.product_uom.compare(m.quantity,target_qty(m,output))==0 for m in raw)
    assert all(m.product_uom_qty==plan[m.id] for m in raw)
    print("MIXED_CONSUMPTION_PILOT:",output,[(m.product_id.default_code,m.bom_line_id.id,m.quantity) for m in raw])
    return totals(raw)
created=[]
ok=False
try:
    # Both yield directions, one complete recipe, not a partial-production flow.
    for output in (75,80,85):
        apply_pilot(output)
    need=totals(raw)
    # Raw move quantities already picked by this MO count as its own claim.
    # Do not subtract quantities reserved by other orders.
    def shortages():
        result={}
        for pid,qty in need.items():
            physical,reserved=stock(pid,kitchen)
            other=max(0.0,reserved-qty)
            missing=max(0.0,qty+other-physical)
            p=env["product.product"].browse(pid)
            if p.uom_id.compare(missing,0)>0:
                result[pid]=missing
        return result
    missing=shortages()
    print("PHYSICAL_SHORTAGE_BEFORE_PRODUCE:",[(env["product.product"].browse(pid).default_code,q) for pid,q in missing.items()])
    assert set(missing).issubset(set(raw.filtered(lambda m:m.bom_line_id.id in actual_ids).product_id.ids)), "STOP_RECIPE_STOCK_SHORTAGE"
    # Only use native MR1 source route already established for this batch.
    # Transfer additional real stock, only in rollback test, never fake quant.
    for pid,qty in missing.items():
        p=env["product.product"].browse(pid)
        candidates=batch._ya_mr_stage_existing("mr1").filtered(lambda x:x.state=="done"
            and x.company_id==company and x.location_dest_id==kitchen and x.location_id.usage=="internal"
            and x.picking_type_id.code=="internal"
            and x.move_ids.filtered(lambda m:m.state=="done" and m.product_id==p))
        routes={(x.location_id.id,x.picking_type_id.id) for x in candidates}
        assert len(routes)==1,("STOP_NEED_NATIVE_MATERIAL_TOPUP",p.default_code,qty,"MR1_SOURCE_AMBIGUOUS")
        src_id,typ_id=next(iter(routes))
        src=env["stock.location"].browse(src_id)
        physical,reserved=stock(pid,src)
        assert p.uom_id.compare(physical-reserved,qty)>=0,("STOP_NEED_NATIVE_MATERIAL_TOPUP",p.default_code,qty,"SOURCE_FREE",physical-reserved)
        transfer=env["stock.picking"].create({"picking_type_id":typ_id,"location_id":src.id,"location_dest_id":kitchen.id,
            "company_id":company.id,"origin":"DEV ROLLBACK MIXED CONSUMPTION PILOT"})
        created.append(transfer.id)
        move=env["stock.move"].create({"picking_id":transfer.id,"product_id":pid,"product_uom":p.uom_id.id,
            "product_uom_qty":qty,"location_id":src.id,"location_dest_id":kitchen.id,"company_id":company.id})
        transfer.action_confirm()
        transfer.action_assign()
        assert p.uom_id.compare(move.quantity,qty)==0,("STOP_TOPUP_RESERVATION",move.quantity,qty)
        move.write({"picked":True})
        move.move_line_ids.write({"picked":True})
        response=transfer.with_context(skip_sms=True,mail_notify_force_send=False).button_validate()
        assert transfer.state=="done",response
        print("NATIVE_ROLLBACK_TOPUP:",p.default_code,qty,transfer.name,src.complete_name)
    assert not shortages(),("STOP_INSUFFICIENT_PHYSICAL_STOCK",shortages())
    print("MIXED_MATERIAL_PHYSICAL_PREFLIGHT_PASS")
    before={p.id:stock(p.id,kitchen)[0] for p in products}
    issues=mo._get_consumption_issues()
    # The current native expected policy still scales all ingredients.
    # Intentionally confirm the native warning for THIS rollback test only.
    # Final automation must change expected mixed basis without disabling warnings.
    assert issues and mo.consumption=="warning"
    response=mo.with_context(skip_redirection=True,mail_notify_force_send=False).button_mark_done()
    assert isinstance(response,dict) and response.get("res_model")=="mrp.consumption.warning",response
    wizard=env["mrp.consumption.warning"].with_context(response["context"]).create({})
    assert wizard.mrp_production_ids==mo and wizard.consumption=="warning"
    print("NATIVE_WARNING_CONFIRMED_FOR_PILOT_ONLY:",len(wizard.mrp_consumption_warning_line_ids))
    response=wizard.action_confirm()
    assert mo.state=="done",response
    assert mo.product_qty==80 and all(m.state=="done" for m in raw)
    for m in raw:
        assert m.product_uom.compare(m.quantity,target_qty(m,85))==0,(m.product_id.default_code,m.quantity,target_qty(m,85))
    finished=mo.move_finished_ids.filtered(lambda m:m.state=="done" and m.product_id==mo.product_id)
    assert finished and sum(finished.mapped("quantity"))==85
    for pid,qty in need.items():
        p=env["product.product"].browse(pid)
        assert p.uom_id.compare(stock(pid,kitchen)[0],before[pid]-qty)==0,(p.default_code,stock(pid,kitchen),before[pid],qty)
    assert mo.product_id.uom_id.compare(stock(mo.product_id.id,kitchen)[0],before[mo.product_id.id]+85)==0
    assert batch._ya_pp1_frozen_facts()==pp1 and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_fg_transfer_ids and not final.line_ids.ya_mo2_fg_picking_ids
    currency=company.currency_id
    material_value=sum(raw.mapped("value"))
    fg_value=sum(finished.mapped("value"))
    expected=material_value+mo.extra_cost*85
    assert mo.product_id.cost_method=="average" and mo.product_id.valuation=="real_time"
    assert material_value>0 and fg_value>0
    assert currency.is_zero(fg_value-expected),("STOP_COST_RECONCILIATION",material_value,fg_value,expected)
    print("NATIVE_MIXED_CONSUMPTION_COST_PASS:","RAW_VALUE:",material_value,"FG_VALUE:",fg_value,
        "UNIT_PRODUCTION_COST:",fg_value/85,"AVCO_AFTER:",mo.product_id.standard_price)
    print("NATIVE_MIXED_OUTPUT_85_PASS:","FROZEN_PLAN:",mo.product_qty,"ACTUAL:",sum(finished.mapped("quantity")))
    ok=True
finally:
    env.cr.rollback()
    env.invalidate_all(flush=False)
    assert snapshot()==baseline, "STOP_ROLLBACK_BASELINE_MISMATCH"
    assert not env["stock.picking"].browse(created).exists(), "STOP_TOPUP_NOT_ROLLED_BACK"
    env.cr.rollback()
    print("EXISTING_MO_STOCK_COST_ROLLBACK_VERIFIED")
    print("DB_MUTATIONS: ROLLED_BACK")
if ok:
    print("NATIVE_MIXED_CONSUMPTION_PILOT_ROLLBACK_PASS")
    print("AUTOMATIC_BOM_CONFIG_AND_GUI: NOT_IMPLEMENTED_YET")
