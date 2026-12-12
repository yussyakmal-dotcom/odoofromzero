"""DEV only, read-only inventory of reusable delivery fields and linked schedules."""
import socket
from collections import Counter, defaultdict
from odoo.addons.ya_store_ro.models.date_labels import format_ymondd

assert socket.gethostname().split(".")[0]=="odoo19c"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
try:
    company=env.company
    print("DATABASE:",env.cr.dbname,"COMPANY:",company.id)
    names=("ya.production.planning","ya.store.ro","ya.package.store.ro","sale.order",
           "ya.packing.batch","ya.sale.mo2.finalization","ya.mr.stage.register",
           "ya.material.requirement.snapshot.line","mrp.production","stock.scrap",
           "stock.picking","ya.final.packing.review","ya.final.packing.release",
           "ya.final.packing.distribution")
    fields_to_check=("delivery_date","delivery_date_label","slot","ya_delivery_date",
                     "ya_delivery_date_label","ya_slot","ya_delivery_schedule_label",
                     "origin","company_id","batch_id","finalization_id","release_id")
    for name in names:
        if name not in env.registry:
            print("REVIEW_MISSING_MODEL:",name)
            continue
        model=env[name]
        print("MODEL:",name)
        for key in fields_to_check:
            f=model._fields.get(key)
            if f:
                print("FIELD:",name,key,f.type,"store",f.store,"readonly",f.readonly,
                      "related",f.related,"compute",f.compute)
        views=env["ir.ui.view"].sudo().search([("model","=",name),("type","in",["list","form","search"]),("active","=",True)])
        for view in views:
            if view.xml_id and (view.xml_id.startswith("ya_") or view.xml_id in (
                "stock.view_picking_form","stock.vpicktree","stock.view_picking_internal_search",
                "stock.stock_scrap_form_view2","stock.stock_scrap_form_view","mrp.mrp_production_form_view",
                "mrp.mrp_production_tree_view","mrp.view_mrp_production_filter")):
                print("VIEW:",name,view.type,view.xml_id)

    stats=Counter()
    schedules={}
    def schedule(rec, date_field="delivery_date", slot_field="slot"):
        if not rec or len(rec)!=1:
            return None
        d=rec[date_field]
        s=rec[slot_field]
        if not d or s not in ("S1","S2","S3"):
            return None
        return (d,s)
    def classify(kind,rec,sources):
        values=[(label,value) for label,value in sources]
        valid={value for label,value in values if value}
        missing=any(not value for label,value in values)
        status=("MISSING" if not valid else "CONFLICT" if len(valid)>1
                else "PARTIAL" if missing else "OK")
        stats[(kind,status)]+=1
        if status!="OK":
            print("REVIEW:",kind,rec.id,rec.display_name,repr(values))
        return next(iter(valid)) if status=="OK" else None
    B=env["ya.packing.batch"].sudo()
    M=env["mrp.production"].sudo()
    P=env["stock.picking"].sudo()
    D=env["ya.final.packing.distribution"].sudo()
    S=env["stock.scrap"].sudo()
    L=env["ya.sale.mo2.release.line"].sudo()
    mo_sources=defaultdict(list)
    for line in L.search([("mo_id.company_id","=",company.id)]):
        mo_sources[line.mo_id.id].append(("MO2",schedule(line.finalization_id.batch_id)))
    for mo in M.search([("company_id","=",company.id),("ya_packing_batch_line_id","!=",False)]):
        mo_sources[mo.id].append(("MO1",schedule(mo.ya_packing_batch_line_id.batch_id)))
    for mo in M.search([("company_id","=",company.id),("ya_package_assembly_batch_id","!=",False)]):
        mo_sources[mo.id].append(("PAKET_MO",schedule(mo.ya_package_assembly_batch_id)))
    for mid,sources in sorted(mo_sources.items()):
        schedules[mid]=classify("MO",M.browse(mid),sources)
    pick_sources=defaultdict(list)
    for key,kind,relation in (
        ("ya_fg_batch_id","PACKING_MO1","ya_fg_batch_id"),
        ("ya_mo2_fg_release_line_id","PACKING_MO2","ya_mo2_fg_release_line_id.finalization_id.batch_id"),
        ("ya_mr_batch_id","MR1","ya_mr_batch_id"),
        ("ya_mr2_finalization_id","MR2","ya_mr2_finalization_id.batch_id"),
        ("ya_store_batch_id","STORE","ya_store_batch_id"),
    ):
        for p in P.search([("company_id","=",company.id),(key,"!=",False)]):
            actual_kind=("STORE_"+str(p.ya_store_stage).upper()) if kind=="STORE" else kind
            pick_sources[p.id].append((actual_kind,schedule(p.mapped(relation))))
            if p.ya_store_stage=="receipt" and kind=="STORE":
                pick_sources[p.id].append(("SOURCE_DISPATCH",schedule(p.ya_source_dispatch_id.ya_store_batch_id)))
    for dist in D.search([("release_id.company_id","=",company.id)]):
        batch=dist.release_id.batch_id
        for p in dist.customer_ids:
            orders=p.move_ids.mapped("sale_line_id.order_id")
            value=schedule(orders,"ya_delivery_date","ya_slot") if len(orders)==1 and orders.company_id==company else None
            pick_sources[p.id].extend([("CUSTOMER_DO",schedule(batch)),("SO",value)])
    pick_schedules={}
    for pid,sources in sorted(pick_sources.items()):
        pick_schedules[pid]=classify(sources[0][0],P.browse(pid),sources)
    for s in S.search([("company_id","=",company.id)]):
        sources=[]
        if s.production_id.id in mo_sources:
            sources.append(("MO",schedules[s.production_id.id]))
        if s.picking_id.id in pick_sources:
            sources.append(("PICKING",pick_schedules[s.picking_id.id]))
        if sources:
            classify("SCRAP",s,sources)
    for name,domain,d,s in (
        ("ya.production.planning",[],"delivery_date","slot"),
        ("ya.store.ro",[],"delivery_date","slot"),
        ("ya.package.store.ro",[],"delivery_date","slot"),
        ("sale.order",[("company_id","=",company.id),("ya_is_capacity_so","=",True)],"ya_delivery_date","ya_slot"),
        ("ya.packing.batch",[],"delivery_date","slot"),
        ("ya.sale.mo2.finalization",[],"delivery_date","slot"),
    ):
        for record in env[name].sudo().search(domain):
            if "company_id" in record._fields and record.company_id and record.company_id!=company:
                continue
            classify(name,record,[("EXISTING",schedule(record,d,s))])
    for (kind,status),count in sorted(stats.items()):
        print("SCHEDULE_COVERAGE:",kind,status,count)
    print("LINKED_MO_COUNT:",len(mo_sources))
    print("LINKED_PICKING_COUNT:",len(pick_sources))
    from odoo.addons.ya_sale_production_capacity.models import mo_scrap_guard
    import inspect
    print("SCRAP_ORIGIN_DEFAULT_LIVE:", "default_origin" in inspect.getsource(mo_scrap_guard.DesignBManufacturingScrapAction.button_scrap))
    print("UNIVERSAL_DELIVERY_SCHEDULE_READONLY_AUDIT_PASS")
    print("BUSINESS_DATA_WRITES: NONE")
finally:
    env.cr.rollback()
