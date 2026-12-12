"""DEV-only native rollback test for the installed automatic consumption addon.
Uses actual existing MO 242 and actual available stock. No top-up or quant edits.
No persistent BoM classification, no Fase1 changes.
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

from odoo.tools import float_compare
assert env["ir.module.module"].sudo().search_count([("name","=","ya_mo_component_consumption"),("state","=","installed")])==1
assert env["ir.module.module"].sudo().search_count([("name","=","stock_no_negative"),("state","=","installed")])==1
assert not raw.filtered("ya_consumption_basis"), "STOP_EXISTING_MO_ALREADY_ADOPTED"
bom_lines=raw.bom_line_id
base_modes={l.id:l.ya_consumption_basis for l in bom_lines}
assert set(base_modes.values())=={"actual"}, "STOP_PILOT_BOM_ALREADY_CONFIGURED"
def expected(m,output):
    return m.product_uom.round(plan[m.id]*output/80) if m.bom_line_id.id in actual_ids else plan[m.id]
def auto(output):
    mo.write({"qty_producing":output})
    mo._set_qty_producing()
    assert mo.product_qty==80
    for m in raw:
        assert m.product_uom.compare(m.quantity,expected(m,output))==0,("STOP_AUTOMATIC_QTY",m.id,m.quantity,expected(m,output))
        assert m.product_uom.compare(m.should_consume_qty,expected(m,output))==0,("STOP_EXPECTED_DISPLAY",m.id,m.should_consume_qty,expected(m,output))
        assert m.product_uom_qty==plan[m.id]
    assert not mo._get_consumption_issues(),("STOP_FALSE_CONSUMPTION_WARNING",mo._get_consumption_issues())
    print("AUTOMATIC_MIXED_QTY_PASS:",output,[(m.product_id.default_code,m.bom_line_id.id,m.quantity) for m in raw])
class UndoProbe(Exception): pass
def post(output):
    auto(output)
    need=totals(raw)
    before={p.id:stock(p.id,kitchen)[0] for p in products}
    # No backorder for final yield of the complete recipe.
    response=mo.with_context(skip_backorder=True,skip_redirection=True,mail_notify_force_send=False).button_mark_done()
    assert mo.state=="done",response
    assert mo.product_qty==80 and all(m.state=="done" for m in raw)
    for m in raw:
        assert m.product_uom.compare(m.quantity,expected(m,output))==0
    finished=mo.move_finished_ids.filtered(lambda m:m.state=="done" and m.product_id==mo.product_id)
    assert finished and sum(finished.mapped("quantity"))==output
    for pid,qty in need.items():
        p=env["product.product"].browse(pid)
        assert p.uom_id.compare(stock(pid,kitchen)[0],before[pid]-qty)==0
        assert p.uom_id.compare(stock(pid,kitchen)[0],0)>=0
    assert mo.product_id.uom_id.compare(stock(mo.product_id.id,kitchen)[0],before[mo.product_id.id]+output)==0
    assert batch._ya_pp1_frozen_facts()==pp1 and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_fg_transfer_ids and not final.line_ids.ya_mo2_fg_picking_ids
    material_value=sum(raw.mapped("value"))
    fg_value=sum(finished.mapped("value"))
    assert material_value>0 and company.currency_id.is_zero(fg_value-material_value-mo.extra_cost*output),("STOP_COST",material_value,fg_value)
    print("NATIVE_AUTOMATIC_YIELD_COST_PASS:",output,"RAW_VALUE:",material_value,"FG_VALUE:",fg_value,"UNIT_COST:",fg_value/output)
ok=False
try:
    bom_lines.filtered(lambda l:l.id not in actual_ids).write({"ya_consumption_basis":"plan"})
    mo._ya_capture_existing_basis()
    assert mo._ya_mixed_consumption_active()
    for output in (75,80,85):
        auto(output)
    # New native MO captures master values but does NOT activate outside Design B.
    try:
        with env.cr.savepoint():
            new=MO.create({"product_id":mo.product_id.id,"product_qty":80,
                "product_uom_id":mo.product_uom_id.id,"bom_id":mo.bom_id.id,
                "picking_type_id":mo.picking_type_id.id,"company_id":company.id,
                "location_src_id":kitchen.id,"location_dest_id":mo.location_dest_id.id})
            assert len(new.move_raw_ids)==10
            assert all(m.ya_consumption_basis==m.bom_line_id.ya_consumption_basis and
                       m.ya_consumption_plan_qty==m.product_uom_qty for m in new.move_raw_ids)
            assert not new._ya_mixed_consumption_active()
            new.action_confirm()
            new.write({"qty_producing":85})
            new._set_qty_producing()
            assert all(m.product_uom.compare(m.quantity,m.product_uom.round(85*m.unit_factor))==0 for m in new.move_raw_ids)
            print("NEW_MO_SNAPSHOT_AND_NON_DESIGN_B_NATIVE_PASS")
            raise UndoProbe()
    except UndoProbe:
        pass
    env.invalidate_all(flush=False)
    # Editing master later must not change this open MO snapshot.
    line=bom_lines.filtered(lambda l:l.id==9234)
    line.write({"ya_consumption_basis":"actual"})
    auto(85)
    line.write({"ya_consumption_basis":"plan"})
    print("MO_SNAPSHOT_IMMUTABILITY_PASS")
    # Actual manual correction remains and generates native warning.
    water=raw.filtered(lambda m:m.bom_line_id.id==9234)
    water.write({"quantity":plan[water.id]-1,"manual_consumption":True,"picked":True})
    mo.write({"qty_producing":80})
    mo._set_qty_producing()
    assert water.quantity==plan[water.id]-1
    issues=mo._get_consumption_issues()
    assert len(issues)==1 and issues[0][1]==water.product_id,issues
    print("MANUAL_CORRECTION_NATIVE_WARNING_PASS")
    water.write({"manual_consumption":False})
    auto(75)
    # Native real reservation of another move; attempt to consume its stock.
    paper=raw.filtered(lambda m:m.bom_line_id.id==9242)
    try:
        with env.cr.savepoint():
            physical,reserved=stock(paper.product_id.id,kitchen)
            assert physical-reserved>=1, "STOP_RESERVATION_PROBE_NEEDS_FREE_PAPER"
            other=env["stock.move"].create({"product_id":paper.product_id.id,
                "product_uom":paper.product_uom.id,"product_uom_qty":1,
                "location_id":kitchen.id,"location_dest_id":paper.location_dest_id.id,
                "company_id":company.id})
            other._action_confirm()
            other._action_assign()
            assert other.state=="assigned" and other.quantity==1
            paper.write({"quantity":paper.product_id.uom_id._compute_quantity(physical,paper.product_uom,round=False),
                         "manual_consumption":True,"picked":True})
            assert other.quantity==1, "STOP_OTHER_RESERVATION_LOST_BEFORE_POST"
            try:
                mo._ya_mixed_source_stock_gate()
            except UserError as exc:
                assert "Stok bahan tidak cukup" in str(exc),str(exc)
                print("OTHER_MO_RESERVATION_GUARD_PASS:",str(exc))
            else:
                raise AssertionError("STOP_OTHER_RESERVATION_BYPASSED")
            raise UndoProbe()
    except UndoProbe:
        pass
    env.invalidate_all(flush=False)
    auto(85)
    # Force a shortage through actual output demand, not inventory adjustment.
    maximum=max(stock(m.product_id.id,kitchen)[0] for m in raw if m.bom_line_id.id in actual_ids)
    blocked=False
    try:
        with env.cr.savepoint():
            auto(int(maximum)+1)
            mo.with_context(skip_backorder=True,skip_redirection=True,mail_notify_force_send=False).button_mark_done()
            raise AssertionError("STOP_INSUFFICIENT_STOCK_WAS_POSTED")
    except UserError as exc:
        assert "Stok bahan tidak cukup" in str(exc),str(exc)
        blocked=True
        print("NATIVE_INSUFFICIENT_STOCK_BLOCKED_PASS:",str(exc))
    assert blocked and mo.state!="done"
    env.invalidate_all(flush=False)
    for output in (75,85):
        try:
            with env.cr.savepoint():
                post(output)
                raise UndoProbe()
        except UndoProbe:
            pass
        env.invalidate_all(flush=False)
        assert mo.state!="done"
    ok=True
finally:
    env.cr.rollback()
    env.invalidate_all(flush=False)
    assert snapshot()==baseline,"STOP_ROLLBACK_BASELINE_MISMATCH"
    assert not raw.filtered("ya_consumption_basis")
    assert {l.id:l.ya_consumption_basis for l in bom_lines}==base_modes
    env.cr.rollback()
    print("MO_BOM_STOCK_COST_ROLLBACK_VERIFIED")
    print("DB_MUTATIONS: ROLLED_BACK")
if ok:
    print("NATIVE_AUTOMATIC_MIXED_CONSUMPTION_ROLLBACK_PASS")
    print("GUI_AND_PERSISTENT_BOM_CONFIGURATION: PENDING")
