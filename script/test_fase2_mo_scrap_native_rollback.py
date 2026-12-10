"""DEV rollback proof of native finished-goods Scrap linked to both Design B waves.
Uses the previously PASS yield fixture (adc1506) for prerequisites only.
No application changes, no PCK transfer, no permanent test stock or records.
""" 
import os
import socket
import inspect
from collections import defaultdict
from datetime import timedelta
from unittest.mock import patch
from odoo import fields, api
from odoo.exceptions import UserError
from odoo.addons.ya_sale_production_capacity.models import consolidation_cutoff_gate as gate
from odoo.addons.ya_sale_production_capacity.models.pp1_native_sources import DB
from odoo.addons.ya_sale_production_capacity.models.final_packing_supply import read_final_packing_kitchen_supply

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_DEV_HOST"
assert env.cr.dbname==DB=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
assert os.getenv("YA_ROLLBACK_MO_SCRAP_TEST")=="YES", "STOP_MISSING_ROLLBACK_OPT_IN"
env=api.Environment(env.cr,env.uid,dict(env.context,tracking_disable=True,
    mail_notify_force_send=False,mail_create_nosubscribe=True,no_reset_password=True,skip_sms=True))
source_code=inspect.getsource(type(env["ya.packing.batch"]).action_ya_fg_move_to_packing)
assert "abs(actual-round(actual))" in source_code and "abs(actual-qty)>1e-7" not in source_code, "STOP_YIELD_PATCH_NOT_LOADED"
print("MODE: NATIVE_DESIGN_B_SCRAP_FIXTURE_ROLLBACK")
print("DATABASE:",env.cr.dbname)
Wizard=env["ya.consolidation.review.wizard"]
Batch=env["ya.packing.batch"]
Plan=env["ya.production.planning"]
Line=env["ya.production.planning.line"]
Sale=env["sale.order"]
RO=env["ya.store.ro"]
Users=env["res.users"].sudo()
Final=env["ya.sale.mo2.finalization"].sudo()
company=env.company
source=Line.browse(3150)
assert source.reference=="10042" and source._capacity_bom().product_qty==250
product=source.product_id
second_source=Line.browse(3151)
second_product=second_source.product_id
second_bom=second_source._capacity_bom()
assert second_product!=product and second_bom.picking_type_id.warehouse_id==source._capacity_bom().picking_type_id.warehouse_id
second_output=int(second_bom.product_uom_id._compute_quantity(second_bom.product_qty,second_product.uom_id,round=False))
assert second_output>0 and second_product.uom_id==second_source.uom_id
store=env["stock.warehouse"].search([("code","=","T_KD"),("company_id","=",company.id)])
assert len(store)==1
sample=Sale.sudo().search([("ya_is_capacity_so","=",True),
    ("partner_id","!=",False),("company_id","=",company.id)],limit=1)
assert sample
slot="S1"
today=fields.Date.context_today(Plan)
for offset in range(19,90):
    day=today+timedelta(days=offset)
    domain=[("delivery_date","=",day),("slot","=",slot)]
    models=(Batch,Plan,RO,Final,env["ya.package.store.ro"],
            env["ya.sale.capacity.reservation"],env["ya.consolidation.closing"],
            env["ya.consolidation.special.cutoff"])
    if any(m.sudo().search_count(domain) for m in models):
        continue
    if Sale.sudo().search_count([("ya_delivery_date","=",day),("ya_slot","=",slot)]):
        continue
    clock=gate.current_clock(env,day,slot)
    if clock["ro_admission_allowed"] and clock["so_admission_allowed"] and clock["ro_cutoff"]:
        break
else:
    raise RuntimeError("STOP_NO_FREE_FUTURE_S1")
print("FIXTURE_SLOT:",day,slot,"POLICY:",clock["cutoff_source"])
second=timedelta(seconds=1)
group_field=next(n for n in ("group_ids","groups_id") if n in Users._fields)
def user(login,group):
    assert not Users.search_count([("login","=",login)])
    return Users.with_context(no_reset_password=True,tracking_disable=True,
        mail_create_nosubscribe=True,mail_notify_force_send=False).create({
        "name":login,"login":login,"company_id":company.id,"company_ids":[(6,0,[company.id])],
        group_field:[(6,0,[env.ref(g).id for g in group])]})
def reject(fn,exc_type,fragment=None):
    try:
        with env.cr.savepoint():
            fn()
    except exc_type as exc:
        assert not fragment or fragment in str(exc),str(exc)
    else:
        raise AssertionError("Unexpected acceptance")
def quote(qty,product=product):
    order=Sale.with_context(default_ya_is_capacity_so=True,tracking_disable=True,
        mail_create_nosubscribe=True,mail_notify_force_send=False).create({
        "partner_id":sample.partner_id.id,"company_id":company.id,
        "warehouse_id":sample.warehouse_id.id,"pricelist_id":sample.pricelist_id.id,
        "ya_delivery_date":day,"ya_slot":slot,
        "order_line":[(0,0,{"product_id":product.id,"name":product.display_name,
            "product_uom_qty":qty,"product_uom_id":product.uom_id.id,"price_unit":product.lst_price})]})
    # Use the current Sales Admin contract: native impact review before Confirm.
    remember(order)
    wizard=remember(env["ya.sale.capacity.confirm.wizard"].with_context(
        tracking_disable=True,mail_notify_force_send=False).create({
        "order_id":order.id,"delivery_date":day,"slot":slot}))
    wizard.action_review_impact()
    assert wizard.impact_digest, "STOP_MISSING_SO_IMPACT_DIGEST"
    wizard.action_check_and_confirm()
    assert order.state in ("sale","done") and not order.picking_ids
    print("FIXTURE_SO_IMPACT_AND_CONFIRM_PASS:",product.default_code,qty)
    return order
Picking=env["stock.picking"]
Quant=env["stock.quant"].sudo()
cdc=env["stock.warehouse"].search([("code","=","CDC"),("company_id","=",company.id)])
kitchen=source._capacity_bom().picking_type_id.warehouse_id
assert len(cdc)==1 and kitchen!=cdc
raw_ids=(source._capacity_bom().bom_line_ids|second_bom.bom_line_ids).mapped("product_id").ids
pck=env["stock.warehouse"].search([("code","=","PCK"),("company_id","=",company.id)])
assert len(pck)==1
raw_ids=sorted(set(raw_ids+[product.id,second_product.id]))
roots=(cdc.lot_stock_id|kitchen.lot_stock_id|pck.lot_stock_id).ids
def sql_stock(cr):
    cr.execute("""SELECT product_id,location_id,company_id,lot_id,owner_id,package_id,
                         SUM(quantity),SUM(reserved_quantity)
        FROM stock_quant WHERE product_id IN %s
        GROUP BY product_id,location_id,company_id,lot_id,owner_id,package_id
        HAVING SUM(quantity)<>0 OR SUM(reserved_quantity)<>0""",(tuple(raw_ids),))
    return {tuple(r[:6]):(float(r[6]),float(r[7])) for r in cr.fetchall()}
persisted=sql_stock(env.cr)
def physical(pid,loc):
    return sum(Quant.search([("product_id","=",pid),("location_id","=",loc.id),
                             ("company_id","=",company.id)]).mapped("quantity"))
def totals(moves):
    out=defaultdict(float)
    for m in moves:
        out[m.product_id.id]+=m.product_uom._compute_quantity(
            m.product_uom_qty,m.product_id.uom_id,round=False)
    return dict(out)

# Every fixture write begins here; no early commit. Inventory roles are
# temporary users as in the existing one-click test, never changes to real users.
created=[]
def remember(record):
    created.extend((record._name,i) for i in record.ids)
    return record

def issue_material(batch,stage,mode):
    wiz=remember(batch.env["ya.mr.stage.wizard"].create({
        "batch_id":batch.id,"stage":stage,"mode":mode}))
    wiz.action_preview()
    wiz.action_issue()
    decision=batch._ya_mr_stage_decision(stage)
    assert len(decision)==1 and decision.mode==mode
    remember(decision)
    pickings=remember(batch._ya_mr_stage_existing(stage))
    print("MR_ISSUED:",stage,mode,"PICKINGS:",pickings.ids)
    for picking in pickings:
        picking.action_confirm()
        picking.action_assign()
        for m in picking.move_ids:
            assert m.state=="assigned" and abs(m.quantity-m.product_uom_qty)<1e-7, (
                "STOP_CDC_MATERIAL_SHORTAGE",stage,m.product_id.default_code,m.quantity,m.product_uom_qty)
        remember(picking.move_ids)
        picking.move_ids.write({"picked":True})
        picking.move_ids.mapped("move_line_ids").write({"picked":True})
        response=picking.with_context(skip_sms=True,mail_notify_force_send=False).button_validate()
        assert picking.state=="done" and all(m.state=="done" for m in picking.move_ids),response
    return pickings

def finished_qty(native):
    moves=native.move_finished_ids.filtered(lambda m:m.product_id==native.product_id)
    assert moves and all(m.state=="done" and m.location_dest_id==native.location_dest_id for m in moves)
    return sum(m.product_uom._compute_quantity(m.quantity,native.product_id.uom_id,round=False) for m in moves)

success=False
try:
    packing=remember(user("__ya_yield_packing_rollback__@example.invalid",
        ["ya_store_ro.group_ya_packing_admin"]))
    inventory=remember(user("__ya_yield_inventory_rollback__@example.invalid",
        ["ya_store_ro.group_ya_packing_admin","stock.group_stock_manager","mrp.group_mrp_manager"]))
    W=Wizard.with_user(packing)
    plan=remember(Plan.create({"delivery_date":day,"slot":slot,
        "kitchen_code":source.planning_id.kitchen_code,
        "workcenter_id":source.planning_id.workcenter_id.id}))
    line=remember(Line.create({"planning_id":plan.id,"product_id":product.id,
        "reference":source.reference,"max_capacity":500,
        "uom_id":source.uom_id.id,"bom_id":source._capacity_bom().id}))
    remember(Line.create({"planning_id":plan.id,"product_id":second_product.id,
        "reference":second_source.reference,"max_capacity":second_output,
        "uom_id":second_source.uom_id.id,"bom_id":second_bom.id}))
    plan.action_publish()
    ro=remember(RO.create({"planning_id":plan.id,"store_warehouse_id":store.id,
        "line_ids":[(0,0,{"product_id":product.id,"reference":product.default_code,
            "qty_requested":4,"uom_id":line.uom_id.id})]}))
    ro.action_confirm()
    early=remember(quote(1))
    w=remember(W.create({"stage":"pp1","delivery_date":day,"slot":slot}))
    with patch.object(gate,"utc_now",return_value=clock["ro_cutoff"]):
        w.action_review()
        response=w.action_release()
    batch=remember(Batch.with_user(inventory).browse(response["res_id"]))
    frozen=batch._ya_pp1_frozen_facts()
    mo=remember(batch.line_ids.mapped("mo_id")).ensure_one()
    assert mo.state=="confirmed" and mo.product_id.id==product.id and mo.product_qty==250
    assert not batch.allocation_ids and not batch.ya_fg_transfer_ids
    issue_material(batch,"mr1","full")
    # PP2 default is Manual Closing; close through the native review wizard.
    # Late SO is confirmed after PP1 and before PP2, while the real slot is open.
    late=remember(quote(250))
    late2=remember(quote(1,second_product))
    w2=remember(W.create({"stage":"pp2","delivery_date":day,"slot":slot}))
    now_clock=gate.current_clock(env,day,slot)
    if now_clock["pp2_mode"]=="scheduled":
        assert now_clock["so_cutoff"],"STOP_NO_CONFIGURED_SO_CUTOFF"
        with patch.object(gate,"utc_now",return_value=now_clock["so_cutoff"]):
            w2.action_close()
            w2.action_release()
    else:
        w2.action_close()
        w2.action_release()
    final=remember(Final.search([("batch_id","=",batch.id)])).ensure_one()
    lines=remember(final.line_ids.with_env(batch.env))
    assert len(lines)==2
    assert {l.product_id.id:l.qty_mo2 for l in lines}=={product.id:250,second_product.id:second_output}
    pp2=final._ya_pp2_frozen_facts()
    issue_material(batch,"mr2","shortage")
    # Actual quantity comes from Produce, not an edit of a completed MO.
    # The yield cases use the same recipe inputs as the frozen plan: one
    # batch can yield a different count. Do not fabricate extra raw stock.
    mos=remember(mo|lines.mapped("mo_id"))
    assert len(mos)==3
    expected_fg=defaultdict(float)
    expected_waves={}
    for native in mos:
        wave="MO1" if native.id==mo.id else "MO2"
        planned=native.product_qty
        target=planned
        assert target>0 and native.product_uom_id==native.product_id.uom_id
        native.action_assign()
        material=totals(native.move_raw_ids)
        raw_plan={m.id:m.product_uom_qty for m in native.move_raw_ids}
        for m in native.move_raw_ids:
            assert m.state=="assigned" and abs(m.quantity-m.product_uom_qty)<1e-7, (
                "STOP_NATIVE_MATERIAL_RESERVATION",native.name,m.product_id.default_code,m.state,m.quantity,m.product_uom_qty)
        initial={pid:physical(pid,kitchen.lot_stock_id) for pid in material}
        fg_pid=native.product_id.id
        initial_fg=physical(fg_pid,kitchen.lot_stock_id)
        native.write({"qty_producing":target})
        native._set_qty_producing()
        # Record actual recipe input through native raw move quantities
        # before marking Done; never force a quant or a Done state.
        for m in native.move_raw_ids:
            m.write({"quantity":raw_plan[m.id],"picked":True})
        issues=native._get_consumption_issues()
        if issues:
            print("NATIVE_CONSUMPTION_REVIEW_REQUIRED:",wave,native.name,
                  "POLICY:",native.consumption,issues)
        response=native.with_context(skip_backorder=True,skip_redirection=True,
            mail_notify_force_send=False).button_mark_done()
        if issues:
            # Follow the actual Odoo 19 Consumption Warning dialog. In this
            # rollback fixture the complete recipe input is intentional.
            # Never set skip_consumption ourselves, never alter BoM policy,
            # and never invoke the manager-only Force action for strict BoMs.
            assert isinstance(response,dict) and response.get("res_model")=="mrp.consumption.warning", (
                "STOP_EXPECTED_NATIVE_CONSUMPTION_WIZARD",response)
            warning=remember(native.env["mrp.consumption.warning"].with_context(
                response["context"]).create({}))
            assert warning.mrp_production_ids.ids==[native.id]
            assert warning.consumption=="warning" and native.consumption=="warning", (
                "STOP_CONSUMPTION_NOT_ALLOWED_WITH_WARNING",warning.consumption)
            expected_issues=sorted((mo.id,p.id,round(used,7),round(expected,7))
                for mo,p,used,expected in issues)
            observed_issues=sorted((l.mrp_production_id.id,l.product_id.id,
                round(l.product_consumed_qty_uom,7),round(l.product_expected_qty_uom,7))
                for l in warning.mrp_consumption_warning_line_ids)
            assert observed_issues==expected_issues,("STOP_CONSUMPTION_WARNING_MISMATCH",
                expected_issues,observed_issues)
            print("NATIVE_CONSUMPTION_WARNING_CONFIRMED_FOR_TEST:",wave,native.name,
                  "LINES:",len(observed_issues))
            response=warning.action_confirm()
        print("NATIVE_PRODUCE_RESULT:",wave,native.name,"FROZEN_PLAN:",planned,
              "TARGET:",target,"NATIVE_PLAN_AFTER:",native.product_qty,"STATE:",native.state,
              "RESPONSE:",response)
        assert native.state=="done" and not native.workorder_ids,response
        actual=finished_qty(native)
        print("NATIVE_MO_VARIANCE:",wave,native.name,"PLAN:",planned,"DONE:",actual)
        assert abs(actual-target)<1e-7,("STOP_NATIVE_OUTPUT_DIFFERS",target,actual)
        assert abs(native.product_qty-planned)<1e-7,("STOP_NATIVE_PLAN_CHANGED",planned,native.product_qty)
        assert all(m.state=="done" for m in native.move_raw_ids)
        for pid,qty in material.items():
            assert abs(physical(pid,kitchen.lot_stock_id)-initial[pid]+qty)<1e-7
        assert abs(physical(fg_pid,kitchen.lot_stock_id)-initial_fg-actual)<1e-7
        expected_fg[fg_pid]+=actual
        expected_waves[(wave,fg_pid)]=actual
    assert len(expected_waves)==3
    assert batch._ya_pp1_frozen_facts()==frozen and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_fg_transfer_ids and not lines.mapped("ya_mo2_fg_picking_ids")
    # Scrap after finished output is posted, before any PCK transfer.
    # Resolve the actual dedicated loss location by company/name rather than
    # assuming native default (which can be Inventory adjustment).
    loss=env["stock.location"].sudo().search([
        ("company_id","=",company.id),("usage","=","inventory"),("name","=","Scrap")])
    assert len(loss)==1,("STOP_REQUIRE_UNIQUE_SCRAP_LOCATION",loss.ids)
    print("DEDICATED_SCRAP_LOCATION:",loss.id,loss.complete_name)
    tag=remember(env["stock.scrap.reason.tag"].create({"name":"QA rollback only - damaged finished product"}))
    def exact_stock(pid,loc):
        quants=Quant.search([("product_id","=",pid),("location_id","=",loc.id),
            ("company_id","=",company.id),("lot_id","=",False),
            ("owner_id","=",False),("package_id","=",False)])
        return sum(quants.mapped("quantity")),sum(quants.mapped("reserved_quantity"))
    proof=[]
    for native in mos:
        wave="MO1" if native.id==mo.id else "MO2"
        # Same SKU produced by both waves; third MO deliberately untouched.
        if native.product_id.id!=product.id:
            continue
        qty=1 if wave=="MO1" else 2
        pid=native.product_id.id
        before_output=finished_qty(native)
        before_finished=native.move_finished_ids.ids
        before_raw=native.move_raw_ids.ids
        source_stock=native.location_dest_id
        src0,res0=exact_stock(pid,source_stock)
        dst0=physical(pid,loss)
        assert src0-res0>=qty,("STOP_FREE_STOCK_INSUFFICIENT",src0,res0,qty)
        action=native.button_scrap()
        assert action["res_model"]=="stock.scrap"
        assert action["context"]["default_production_id"]==native.id
        assert pid in action["context"]["product_ids"]
        scrap=remember(native.env["stock.scrap"].with_context(action["context"]).create({
            "production_id":native.id,"company_id":company.id,"product_id":pid,
            "product_uom_id":native.product_id.uom_id.id,"scrap_qty":qty,
            "location_id":source_stock.id,"scrap_location_id":loss.id,
            "scrap_reason_tag_ids":[(6,0,tag.ids)],"should_replenish":False}))
        assert scrap.state=="draft" and scrap.scrap_qty==qty
        assert scrap.location_id==source_stock and scrap.scrap_location_id==loss
        result=scrap.action_validate()
        assert scrap.state=="done",("STOP_NATIVE_SCRAP_NOT_DONE",result)
        move=remember(scrap.move_ids)
        assert len(move)==1 and move.state=="done" and move.scrap_id==scrap
        assert move.production_id==native and not move.raw_material_production_id
        assert move.product_id==native.product_id and move.location_id==source_stock
        assert move.location_dest_id==loss and move.company_id==company
        actual=move.product_uom._compute_quantity(move.quantity,native.product_id.uom_id,round=False)
        assert actual==qty and scrap.date_done and scrap in native.scrap_ids
        assert move.id not in native.move_finished_ids.ids
        assert native.move_finished_ids.ids==before_finished and native.move_raw_ids.ids==before_raw
        assert finished_qty(native)==before_output and native.product_qty==250
        src1,res1=exact_stock(pid,source_stock)
        assert abs(src1-src0+qty)<1e-7 and abs(res1-res0)<1e-7 and src1>=res1
        assert abs(physical(pid,loss)-dst0-qty)<1e-7
        proof.append((wave,native.name,scrap.id,move.id,before_output,actual,before_output-actual))
        print("NATIVE_SCRAP_PROOF:",wave,native.name,"SCRAP:",scrap.id,"MOVE:",move.id,
              "FINISHED_ACTUAL:",before_output,"SCRAPPED:",actual,"NET_ENTITLEMENT:",before_output-actual,
              "SOURCE_PHYSICAL_DELTA:",src1-src0,"SOURCE_RESERVED_DELTA:",res1-res0)
    assert len(proof)==2
    assert sorted((r[0],r[4],r[5],r[6]) for r in proof)==[
        ("MO1",250.0,1.0,249.0),("MO2",250.0,2.0,248.0)]
    assert not batch.ya_fg_transfer_ids and not lines.mapped("ya_mo2_fg_picking_ids")
    assert not batch.ya_store_delivery_ids and not batch.ya_package_assembly_mo_ids and not batch.allocation_ids
    assert batch._ya_pp1_frozen_facts()==frozen and final._ya_pp2_frozen_facts()==pp2
    print("NATIVE_SCRAP_LINK_AND_NET_ENTITLEMENT_PROOF:",proof)
    print("PCK_TRANSFER_NOT_EXECUTED: YES")
    success=True
finally:
    env.cr.rollback()
    print("EXPLICIT_ROLLBACK_EXECUTED")
    env.invalidate_all(flush=False)
    with env.registry.cursor() as cr:
        cr.execute("SET TRANSACTION READ ONLY")
        observed=sql_stock(cr)
        assert set(observed)==set(persisted),"ROLLBACK_QUANT_KEYS_CHANGED"
        for k,v in persisted.items():
            assert all(abs(a-b)<1e-7 for a,b in zip(v,observed[k])),(k,v,observed[k])
    for model,ident in created:
        assert not env[model].sudo().browse(ident).exists(),("ROLLBACK_RECORD_REMAINS",model,ident)
    print("FIXTURE_AND_STOCK_ROLLBACK_VERIFIED")
assert success
print("NATIVE_MO1_MO2_SCRAP_ROLLBACK_PASS")
print("DB_MUTATIONS: ROLLED_BACK")
