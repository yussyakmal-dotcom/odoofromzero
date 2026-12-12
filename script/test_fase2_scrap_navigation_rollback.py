"""DEV rollback QA for the new Scrap list/action; native linked fixture prerequisites.
Tests operator menu, MO2-first eligibility, native dialog, list quantities and
removal after handoff. No lasting Scrap, stock, BoM, or user changes.
"""
import os
import socket
import inspect
from collections import defaultdict
from datetime import timedelta
from unittest.mock import patch
from odoo import fields, api
from odoo.exceptions import UserError, AccessError
from odoo.addons.ya_sale_production_capacity.models import consolidation_cutoff_gate as gate
from odoo.addons.ya_sale_production_capacity.models.pp1_native_sources import DB
from odoo.addons.ya_sale_production_capacity.models.final_packing_supply import read_final_packing_kitchen_supply

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_DEV_HOST"
assert env.cr.dbname==DB=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
assert os.getenv("YA_ROLLBACK_SCRAP_NAV_TEST")=="YES", "STOP_MISSING_ROLLBACK_OPT_IN"
env=api.Environment(env.cr,env.uid,dict(env.context,tracking_disable=True,
    mail_notify_force_send=False,mail_create_nosubscribe=True,no_reset_password=True,skip_sms=True))
assert env["ir.module.module"].sudo().search_count([("name","=","ya_mo_component_consumption"),("state","=","installed")])==1
print("MODE: NATIVE_DESIGN_B_SCRAP_NAV_ROLLBACK")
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

basis_lines=(source._capacity_bom()|second_bom).bom_line_ids
base_basis={l.id:l.ya_consumption_basis for l in basis_lines}
actual_cats={"All / Packaging","All / Bahan Baku / Percetakan"}
wanted={}
for l in basis_lines:
    cat=l.product_id.categ_id.complete_name
    assert l.product_id.is_storable and l.product_id.tracking=="none" and not l.operation_id
    assert cat in actual_cats or cat in ("All / WIP Dapur","All / Premix") or (
        cat.startswith("All / Bahan Baku / ") and cat not in ("All / Bahan Baku / Lain","All / Bahan Baku / Mainan")),("STOP_UNREVIEWED_INPUT",l.id,cat)
    wanted[l.id]="actual" if cat in actual_cats else "plan"
success=False
try:
    for mode in ("plan","actual"):
        basis_lines.filtered(lambda l:wanted[l.id]==mode).write({"ya_consumption_basis":mode})
    print("TEMPORARY_REVIEWED_BOM_MODES:",len(basis_lines))
    packing=remember(user("__ya_yield_packing_rollback__@example.invalid",
        ["ya_store_ro.group_ya_packing_admin"]))
    inventory=remember(user("__ya_yield_inventory_rollback__@example.invalid",
        ["ya_store_ro.group_ya_packing_admin","stock.group_stock_manager","mrp.group_mrp_manager"]))
    operator=remember(user("__ya_scrap_nav_operator__@example.invalid",
        ["mrp.group_mrp_user","stock.group_stock_user"]))
    outsider=remember(user("__ya_scrap_nav_outsider__@example.invalid",["base.group_user"]))
    Nav=env["mrp.production"].with_user(operator)
    assert not operator.has_group("stock.group_stock_manager") and not operator.has_group("mrp.group_mrp_manager")
    reject(lambda:env["mrp.production"].with_user(outsider).action_ya_open_scrap_production(),AccessError)
    menu=env.ref("ya_mo_scrap_navigation.menu_scrap_production")
    assert menu.parent_id==env.ref("ya_workflow_navigation.menu_ya_during_production")
    assert menu.action==env.ref("ya_mo_scrap_navigation.action_scrap_production_menu")
    view=env.ref("ya_mo_scrap_navigation.view_scrap_production_list")
    assert view.model=="mrp.production"
    from lxml import etree
    arch=view._get_combined_arch()
    if isinstance(arch,(str,bytes)):
        arch=etree.fromstring(arch.encode() if isinstance(arch,str) else arch)
    assert len(arch.xpath("//button[@name='action_ya_scrap_from_list']"))==1
    print("SCRAP_MENU_VIEW_AND_ROLE_PASS")
    def visible_ids():
        action=menu.action.with_user(operator).run()
        assert action["res_model"]=="mrp.production"
        assert action["view_id"]==view.id or (isinstance(action["view_id"],(list,tuple)) and action["view_id"][0]==view.id)
        return set(Nav.search(action["domain"]).ids)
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
    assert not set(mos.ids)&visible_ids()
    reject(lambda:Nav.browse(mo.id).action_ya_scrap_from_list(),UserError)
    print("SCRAP_CONFIRMED_MOS_HIDDEN_PASS")
    # Run MO2 first and do not require MO1 to be Done to offer Scrap.
    for native in mos.sorted(key=lambda r:r.id==mo.id):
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
        assert native._ya_mixed_consumption_active(),("STOP_SNAPSHOT_NOT_ACTIVE",wave,native.name)
        native._ya_check_mixed_structure()
        material=defaultdict(float)
        for m in native.move_raw_ids:
            assert m.ya_consumption_basis==wanted[m.bom_line_id.id]
            assert m.ya_consumption_plan_qty==raw_plan[m.id]
            expected=m.product_uom.round(raw_plan[m.id] if m.ya_consumption_basis=="plan" else raw_plan[m.id]*target/planned)
            assert m.product_uom.compare(m.quantity,expected)==0,("STOP_AUTO_QTY",wave,m.id,m.quantity,expected)
            assert m.product_uom.compare(m.should_consume_qty,expected)==0
            assert m.picked
            material[m.product_id.id]+=m.product_uom._compute_quantity(expected,m.product_id.uom_id,round=False)
        assert not native._get_consumption_issues(),("STOP_FALSE_WARNING",wave,native._get_consumption_issues())
        print("NEW_LINKED_MO_AUTOMATIC_BASIS_PASS:",wave,native.name,planned,target)
        response=native.with_context(skip_backorder=True,skip_redirection=True,
            mail_notify_force_send=False).button_mark_done()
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
        finished=native.move_finished_ids.filtered(lambda m:m.product_id==native.product_id and m.state=="done")
        assert native.product_id.cost_method=="average" and native.product_id.valuation=="real_time"
        raw_value=sum(native.move_raw_ids.mapped("value"))
        fg_value=sum(finished.mapped("value"))
        assert company.currency_id.is_zero(fg_value-raw_value-native.extra_cost*actual),("STOP_COST",wave,raw_value,fg_value)
        print("LINKED_MO_COST_PASS:",wave,native.name,raw_value,fg_value)
        nav=Nav.browse(native.id)
        assert native.id in visible_ids()
        assert nav.ya_scrap_nav_status=="ready" and nav.ya_scrap_nav_wave==wave
        assert nav.ya_scrap_nav_actual==actual and nav.ya_scrap_nav_loss==0 and nav.ya_scrap_nav_net==actual
        action=nav.action_ya_scrap_from_list()
        ctx=action["context"]
        assert action["res_model"]=="stock.scrap" and ctx["default_production_id"]==native.id
        assert ctx["default_product_id"]==native.product_id.id
        assert ctx["default_location_id"]==native.location_dest_id.id and not ctx["default_should_replenish"]
        loss=0
        if wave=="MO2" and native.product_id==product:
            assert mo.state!="done" and mo.id not in visible_ids()
            print("SCRAP_MO2_ELIGIBLE_BEFORE_MO1_DONE_PASS")
            tag=remember(env["stock.scrap.reason.tag"].create({"name":"QA Scrap menu only"}))
            scrap=remember(nav.env["stock.scrap"].with_context(ctx).create({
                "scrap_qty":2,"scrap_reason_tag_ids":[(6,0,tag.ids)]}))
            assert scrap.production_id.id==native.id and scrap.product_id.id==native.product_id.id
            assert scrap.location_id.id==native.location_dest_id.id
            result=scrap.action_validate()
            assert scrap.state=="done" and scrap.create_uid==operator,result
            remember(scrap.move_ids)
            loss=2
            env.invalidate_all()
            assert nav.ya_scrap_nav_status=="ready" and nav.ya_scrap_nav_actual==actual
            assert nav.ya_scrap_nav_loss==2 and nav.ya_scrap_nav_net==actual-2
            print("SCRAP_DIRECT_NATIVE_OPERATOR_POST_AND_NET_PASS")
        print("SCRAP_LIST_NATIVE_DIALOG_PASS:",wave,native.name,actual,loss)
        expected_fg[fg_pid]+=actual-loss
        expected_waves[(wave,fg_pid)]=actual-loss
    assert len(expected_waves)==3
    assert batch._ya_pp1_frozen_facts()==frozen and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_fg_transfer_ids and not lines.mapped("ya_mo2_fg_picking_ids")
    before_fg={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in expected_fg}
    batch.action_ya_fg_move_to_packing()
    fg1=remember(batch.ya_fg_transfer_ids)
    fg2=remember(lines.mapped("ya_mo2_fg_picking_ids"))
    fg=fg1|fg2
    remember(fg.mapped("move_ids"))
    assert len(fg1)==1 and len(fg2)==2
    assert all(p.state=="done" and p.location_id==kitchen.lot_stock_id and
               p.location_dest_id==pck.lot_stock_id for p in fg)
    supply=read_final_packing_kitchen_supply(batch)
    assert {(r["wave"],r["product_id"]):r["qty"] for r in supply["receipt_proofs"]}==expected_waves
    assert {r["product_id"]:r["mo1_mo2_received_qty"] for r in supply["rows"]}==dict(expected_fg)
    for pid,qty in expected_fg.items():
        assert abs(physical(pid,kitchen.lot_stock_id)-before_fg[pid][0]+qty)<1e-7
        assert abs(physical(pid,pck.lot_stock_id)-before_fg[pid][1]-qty)<1e-7
    print("NATIVE_SCRAP_NAV_RECEIPT_PROOFS:",supply["receipt_proofs"])
    env.invalidate_all()
    assert not set(mos.ids)&visible_ids()
    for native in mos:
        reject(lambda:Nav.browse(native.id).action_ya_scrap_from_list(),UserError)
    print("SCRAP_AFTER_HANDOFF_HIDDEN_AND_BLOCKED_PASS")
    before_repeat={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in expected_fg}
    batch.action_ya_fg_move_to_packing()
    assert set((batch.ya_fg_transfer_ids|lines.mapped("ya_mo2_fg_picking_ids")).ids)==set(fg.ids)
    assert before_repeat=={pid:(physical(pid,kitchen.lot_stock_id),physical(pid,pck.lot_stock_id)) for pid in expected_fg}
    assert batch._ya_pp1_frozen_facts()==frozen and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_store_delivery_ids and not batch.ya_package_assembly_mo_ids and not batch.allocation_ids
    assert not (early|late|late2).mapped("picking_ids")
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
    assert {l.id:l.ya_consumption_basis for l in basis_lines}==base_basis
    print("FIXTURE_STOCK_AND_BOM_ROLLBACK_VERIFIED")
assert success
print("NATIVE_SCRAP_NAVIGATION_ROLLBACK_PASS")
print("DB_MUTATIONS: ROLLED_BACK")
