"""Explicit DEV-only bulk activation of the 444 BoMs from the owner-reviewed preview.
No MO writes, no changes to BoM quantities, no stock/accounting posting.
Run during a quiet DEV configuration window. Output includes old modes for reversal.
"""
import os, socket, json, hashlib
from collections import Counter
from odoo.addons.ya_sale_production_capacity.models.mo_scrap_guard import design_b_batch
assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
assert os.getenv("YA_APPLY_REVIEWED_BOM_BASIS")=="YES", "STOP_EXPLICIT_OPT_IN"
assert env.user.has_group("mrp.group_mrp_manager")
env.cr.rollback()
env.invalidate_all(flush=False)
ACTUAL={"All / Packaging","All / Bahan Baku / Percetakan"}
RECIPE_EXCEPT={"All / Bahan Baku / Mainan","All / Bahan Baku / Lain"}
FG_ROOT="All / Produk Jadi / "
# Assembly and ambiguous inputs stay entirely native until owner review.
def component(line):
    p=line.product_id
    cat=p.categ_id.complete_name
    if line.operation_id or p.tracking!="none" or not p.is_storable:
        return "review"
    if cat in ACTUAL:
        return "actual"
    if cat in RECIPE_EXCEPT:
        return "review"
    if cat.startswith("All / Bahan Baku / ") or cat in ("All / Premix","All / WIP Dapur"):
        return "plan"
    return "review"
def classify(bom):
    cat=bom.product_tmpl_id.categ_id.complete_name
    rows=bom.bom_line_ids
    if (bom.type!="normal" or not rows or bom.operation_ids or bom.byproduct_ids
            or bom.product_tmpl_id.tracking!="none"):
        return "review_structure"
    if not cat.startswith(FG_ROOT) or cat==FG_ROOT+"Paket":
        return "review_output_category"
    if any(component(l)=="review" for l in rows):
        return "review_component"
    if not any(component(l)=="plan" for l in rows):
        return "review_no_recipe"
    return "candidate"
try:
    for addon in ("ya_mo_component_consumption","stock_no_negative"):
        assert env["ir.module.module"].sudo().search_count([("name","=",addon),("state","=","installed")])==1
    # Stop rather than wait for another write to the relevant master or MO records.
    env.cr.execute("LOCK TABLE mrp_bom, mrp_bom_line, mrp_production, stock_move IN SHARE ROW EXCLUSIVE MODE NOWAIT")
    boms=env["mrp.bom"].sudo().search([("active","=",True),("company_id","in",[False]+env.companies.ids)])
    assert len(boms)==955 and len(boms.bom_line_ids)==8502, "STOP_MASTER_COUNT_DRIFT"
    classifications=Counter(classify(b) for b in boms)
    assert classifications=={"candidate":444,"review_component":94,"review_output_category":417},classifications
    candidates=boms.filtered(lambda b:classify(b)=="candidate")
    digest=hashlib.sha256(",".join(map(str,sorted(candidates.ids))).encode()).hexdigest()
    assert digest=="8ef953dae003e2914a73b17732296c96237989b403d9d96fa146c1d822f24d80","STOP_CANDIDATE_ID_DRIFT"
    all_lines=boms.bom_line_ids
    desired={l.id:component(l) for l in candidates.bom_line_ids}
    assert Counter(desired.values())=={"plan":4202,"actual":784}
    old={l.id:l.ya_consumption_basis for l in all_lines}
    changes={i:m for i,m in desired.items() if old[i]!=m}
    assert all(old[i]=="actual" and m=="plan" for i,m in changes.items()),"STOP_EXISTING_CUSTOM_BASIS"
    assert len(changes) in (4194,0),("STOP_CHANGE_COUNT_DRIFT",len(changes))
    # No retroactive snapshot changes; stop if a new linked open order needs review.
    mos=env["mrp.production"].sudo().search([("state","not in",["done","cancel"]),("bom_id","in",candidates.ids)])
    for mo in mos:
        if design_b_batch(mo,mo.product_id):
            assert all(m.ya_consumption_basis==desired.get(m.bom_line_id.id) for m in mo.move_raw_ids if m.bom_line_id),("STOP_OPEN_MO_REVIEW",mo.id,mo.name)
            assert mo._ya_mixed_consumption_active(),("STOP_OPEN_MO_NOT_ACTIVE",mo.id,mo.name)
    def business_counts():
        env.cr.execute("""SELECT
          (SELECT count(*) FROM mrp_production),
          (SELECT count(*) FROM stock_move),
          (SELECT count(*) FROM stock_move_line),
          (SELECT count(*) FROM stock_picking),
          (SELECT count(*) FROM account_move),
          (SELECT count(*) FROM stock_quant)""")
        return env.cr.fetchone()
    before=business_counts()
    def facts():
        return {l.id:(l.bom_id.id,l.product_id.id,l.product_qty,l.product_uom_id.id)
                for l in all_lines}
    master=facts()
    print("APPROVED_CANDIDATE_BOMS:",len(candidates))
    print("BASELINE_MODE_BACKUP_JSON:",json.dumps({i:old[i] for i in changes},sort_keys=True),flush=True)
    print("CHANGE_COUNT:",len(changes),flush=True)
    if changes:
        env["mrp.bom.line"].sudo().browse(sorted(changes)).write({"ya_consumption_basis":"plan"})
    env.flush_all()
    assert facts()==master, "STOP_BOM_RECIPE_CHANGED"
    assert business_counts()==before,"STOP_BUSINESS_RECORD_COUNT_CHANGED"
    assert all(l.ya_consumption_basis==desired.get(l.id,old[l.id]) for l in all_lines),"STOP_MAPPING_MISMATCH"
    for code in ("10043","10040","12379","10042","10039"):
        for b in candidates.filtered(lambda b:b.product_tmpl_id.default_code==code or b.product_id.default_code==code):
            print("VERIFIED_SAMPLE:",code,b.id,dict(Counter(b.bom_line_ids.mapped("ya_consumption_basis"))))
    env.cr.commit()
    print("DEV_BULK_COMPONENT_BASIS_APPLY_PASS")
    print("CANDIDATE_BOMS: 444; PLAN_LINES: 4202; ACTUAL_LINES: 784")
    print("CHANGED_LINES:",len(changes))
    print("REVIEW_BOMS_UNCHANGED: 511")
    print("RECIPE_QTY_UOM_UNCHANGED: YES")
    print("MO_SNAPSHOT_WRITES: NONE")
    print("STOCK_ACCOUNTING_POSTING: NONE")
except Exception:
    env.cr.rollback()
    print("BULK_COMPONENT_BASIS_APPLY_ROLLED_BACK")
    raise
