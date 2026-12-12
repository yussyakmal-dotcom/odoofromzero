"""Explicit DEV-only pilot activation for Tuna Pastry BoM 1008 and MO242.
Persist only the reviewed component modes and native MO consumption preview.
No produce, no finished move, no physical stock adjustment, no mass mapping.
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


assert mo.bom_id.id==1008, "STOP_WRONG_BOM"
assert env["ir.module.module"].sudo().search_count([("name","=","ya_mo_component_consumption"),("state","=","installed")])==1
assert env["ir.module.module"].sudo().search_count([("name","=","stock_no_negative"),("state","=","installed")])==1
bom_lines=raw.bom_line_id
assert set(mo.bom_id.bom_line_ids.ids)==set(range(9234,9244)), "STOP_BOM_CHANGED"
assert not raw.filtered("manual_consumption"), "STOP_MANUAL_CONSUMPTION_PRESENT"
for m in raw:
    assert m.bom_line_id.bom_id==mo.bom_id
    assert m.product_id==m.bom_line_id.product_id
    cat=m.product_id.categ_id.complete_name
    assert (cat in ("All / Packaging","All / Bahan Baku / Percetakan"))==(m.bom_line_id.id in actual_ids), ("STOP_CLASSIFICATION",m.id,cat)
wanted={l.id:("actual" if l.id in actual_ids else "plan") for l in bom_lines}
try:
    # Only the chosen BoM and chosen test MO are adopted. Existing MO elsewhere unchanged.
    if raw.filtered("ya_consumption_basis"):
        assert all(m.ya_consumption_basis==wanted[m.bom_line_id.id] for m in raw), "STOP_PARTIAL_OR_DIFFERENT_ADOPTION"
        assert {l.id:l.ya_consumption_basis for l in bom_lines}==wanted
        print("ALREADY_ADOPTED_PILOT")
    else:
        assert all(l.ya_consumption_basis=="actual" for l in bom_lines), "STOP_EXISTING_BOM_CONFIGURATION"
        bom_lines.filtered(lambda l:l.id not in actual_ids).write({"ya_consumption_basis":"plan"})
        mo._ya_capture_existing_basis()
    assert mo._ya_mixed_consumption_active()
    mo._ya_check_mixed_structure()
    # Reset actual preview to 80 so operator can change 75 then 85 via real UI.
    mo.write({"qty_producing":80})
    mo._set_qty_producing()
    assert mo.product_qty==80 and mo.qty_producing==80 and not mo.qty_produced
    assert mo.state not in ("done","cancel")
    assert all(m.product_uom_qty==plan[m.id] and m.product_uom.compare(m.quantity,plan[m.id])==0
               and m.product_uom.compare(m.should_consume_qty,plan[m.id])==0 for m in raw)
    assert not mo._get_consumption_issues()
    mo._ya_mixed_source_stock_gate()
    assert batch._ya_pp1_frozen_facts()==pp1 and final._ya_pp2_frozen_facts()==pp2
    assert not batch.ya_fg_transfer_ids and not final.line_ids.ya_mo2_fg_picking_ids and not batch.ya_store_delivery_ids
    after=snapshot()
    # Physical balances by exact quant key must remain unchanged, although
    # native reservation quantities/zero-quantity quant rows may change.
    def physical(rows):
        out=defaultdict(float)
        for qid,pid,lid,qty,res in rows:
            out[(pid,lid)]+=qty
        return {k:v for k,v in out.items() if abs(v)>1e-7}
    assert physical(after[0])==physical(baseline[0]), "STOP_PHYSICAL_STOCK_CHANGED"
    assert after[-1]==baseline[-1], "STOP_PRODUCT_COST_CHANGED"
    for m in raw:
        print("PILOT_COMPONENT:",m.product_id.default_code,m.bom_line_id.id,
              m.ya_consumption_basis,"PLAN:",m.product_uom_qty,"PREVIEW:",m.quantity)
    env.cr.commit()
    print("DEV_TUNA_PASTRY_PILOT_CONFIGURATION_PASS")
    print("BOM_ID: 1008 MO_ID: 242 MO: PST/MO/00054")
    print("MO_PREVIEW: 80 / 80; PRODUCED: 0")
    print("PHYSICAL_STOCK_AND_PRODUCT_COST_UNCHANGED")
    print("PERSISTENT_SCOPE: ONE BOM (8 PLAN + 2 ACTUAL), ONE OPEN TEST MO")
    print("GUI: READY; NO PRODUCTION POSTED")
except Exception:
    env.cr.rollback()
    print("PILOT_CONFIGURATION_ROLLED_BACK")
    raise
