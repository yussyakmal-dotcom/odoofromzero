"""DEV read-only preview: classify BoM component basis, never apply automatically."""
import socket
from collections import Counter, defaultdict
from odoo.addons.ya_sale_production_capacity.models.mo_scrap_guard import design_b_batch
assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
env.cr.execute("SHOW transaction_read_only")
assert env.cr.fetchone()[0]=="on"
print("MODE: READ_ONLY_BULK_COMPONENT_BASIS_PREVIEW")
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
    assert env["ir.module.module"].sudo().search_count([("name","=","ya_mo_component_consumption"),("state","=","installed")])==1
    boms=env["mrp.bom"].sudo().search([("active","=",True),("company_id","in",[False]+env.companies.ids)])
    buckets=defaultdict(list)
    counts=Counter()
    categories=Counter()
    reviewcats=Counter()
    candidates={}
    for b in boms:
        result=classify(b)
        buckets[result].append(b.id)
        categories[(b.product_tmpl_id.categ_id.complete_name,result)]+=1
        if result=="candidate":
            candidates[b.id]={l.id:component(l) for l in b.bom_line_ids}
            for l in b.bom_line_ids:
                mode=component(l)
                counts[mode]+=1
                counts["change" if l.ya_consumption_basis!=mode else "unchanged"]+=1
        else:
            for l in b.bom_line_ids:
                if component(l)=="review":
                    reviewcats[l.product_id.categ_id.complete_name]+=1
            print("REVIEW_BOM:",b.id,b.code,b.product_tmpl_id.default_code,b.product_tmpl_id.name,result,
                  "REVIEW_INPUTS:",[(l.product_id.default_code,l.product_id.categ_id.complete_name)
                                    for l in b.bom_line_ids if component(l)=="review"])
    print("BOM_TOTAL:",len(boms),"LINE_TOTAL:",len(boms.bom_line_ids))
    print("BOM_CLASSIFICATION_COUNTS:",{k:len(v) for k,v in sorted(buckets.items())})
    print("CANDIDATE_LINE_COUNTS:",dict(counts))
    print("REVIEW_COMPONENT_CATEGORIES:",dict(reviewcats))
    for (cat,result),n in sorted(categories.items()):
        print("OUTPUT_CATEGORY:",cat,result,n)
    print("CANDIDATE_BOM_IDS:",sorted(candidates))
    for code in ("12379","10043","10040","10042","10039"):
        for b in boms.filtered(lambda b:b.product_tmpl_id.default_code==code or b.product_id.default_code==code):
            print("SAMPLE_BOM:",code,b.id,classify(b),
                  [(l.id,l.product_id.default_code,l.ya_consumption_basis,component(l)) for l in b.bom_line_ids])
    mos=env["mrp.production"].sudo().search([("state","in",["confirmed","progress","to_close"]),
        ("company_id","in",env.companies.ids)])
    for mo in mos:
        batch=design_b_batch(mo,mo.product_id)
        if not batch:
            continue
        raw=mo.move_raw_ids
        status="review"
        if (mo.bom_id.id in candidates and not mo.qty_produced and not mo.workorder_ids
                and not mo.move_byproduct_ids and mo.backorder_sequence<=1
                and raw and not raw.filtered(lambda m:m.state in ("done","cancel") or not m.bom_line_id or m.manual_consumption)):
            if not raw.filtered("ya_consumption_basis"):
                status="review_existing_open_mo_explicit_adoption"
            elif all(m.ya_consumption_basis==candidates[mo.bom_id.id].get(m.bom_line_id.id) for m in raw):
                status="already_matching_snapshot"
            else:
                status="review_existing_snapshot_no_overwrite"
        print("OPEN_DESIGN_B_MO:",mo.id,mo.name,mo.product_id.default_code,mo.state,
              "BOM:",mo.bom_id.id,"BATCH:",batch.id,"PLAN:",mo.product_qty,
              "PREVIEW:",mo.qty_producing,"PRODUCED:",mo.qty_produced,"CLASS:",status)
    target=env["mrp.production"].sudo().browse(242).exists()
    if target:
        batch=design_b_batch(target,target.product_id)
        print("TUNA_GUI_EVIDENCE:",target.name,target.state,"PLAN:",target.product_qty,
              "DONE:",[(m.id,m.quantity,m.value,m.state) for m in target.move_finished_ids if m.product_id==target.product_id],
              "BATCH:",batch.id)
        if batch:
            print("TUNA_PACKING_TRANSFERS:",[(p.name,p.state,[(m.product_id.default_code,m.quantity)
                  for m in p.move_ids if m.product_id==target.product_id]) for p in batch.ya_fg_transfer_ids])
            print("TUNA_BATCH_ALLOCATIONS:",len(batch.allocation_ids),"DELIVERIES:",len(batch.ya_store_delivery_ids))
    print("BULK_COMPONENT_BASIS_PREVIEW_PASS")
    print("BUSINESS_DATA_WRITES: NONE")
finally:
    env.cr.rollback()
