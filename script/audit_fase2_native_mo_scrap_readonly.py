"""Read-only DEV evidence for native Scrap design. No ORM create/write/action calls."""
import inspect
import socket
from lxml import etree

assert socket.gethostname().split(".")[0]=="odoo19c", "STOP_WRONG_DEV_HOST"
assert env.cr.dbname=="erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
# Odoo shell may have issued queries already. Roll back before read-only SET.
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
env.cr.execute("SHOW transaction_read_only")
assert env.cr.fetchone()[0]=="on"
print("MODE: READ_ONLY_NATIVE_MO_SCRAP_DESIGN")
print("HOST:",socket.gethostname(),"DATABASE:",env.cr.dbname)
try:
    S=env["stock.scrap"].sudo()
    M=env["mrp.production"].sudo()
    Move=env["stock.move"].sudo()
    Batch=env["ya.packing.batch"].sudo()
    Final=env["ya.sale.mo2.finalization"].sudo()
    for model,names in ((S,("production_id","workorder_id","picking_id","product_id","product_uom_id",
                           "scrap_qty","location_id","scrap_location_id","scrap_reason_tag_ids",
                           "state","date_done","move_ids","should_replenish","lot_id","owner_id","package_id",
                           "create_uid","write_uid")),
                        (M,("move_finished_ids","move_raw_ids","scrap_ids","scrap_count","ya_packing_batch_line_id")),
                        (Move,("scrap_id","scrapped","production_id","raw_material_production_id",
                              "location_id","location_dest_id","quantity","state"))):
        for n in names:
            f=model._fields.get(n)
            print("FIELD:",model._name,n,dict(type=f.type,relation=getattr(f,"comodel_name",None),
                  domain=str(getattr(f,"domain",None)),stored=f.store,readonly=f.readonly) if f else "MISSING")
    # Record native and installed override locations, and relevant source.
    for model,names in ((S,("action_validate","do_scrap","check_available_qty","_prepare_move_values","_compute_location_id","write")),
                        (M,("button_scrap","action_see_move_scrap")),
                        (Batch,("action_ya_fg_move_to_packing",)),
                        (env["ya.sale.mo2.release.line"],("_ya_create_mo2_fg_transfer",))):
        for n in names:
            for cls in type(model).__mro__:
                fn=cls.__dict__.get(n)
                if not fn:
                    continue
                try:
                    source=inspect.getsource(fn)
                    print("METHOD:",model._name,n,inspect.getsourcefile(fn),inspect.getsourcelines(fn)[1])
                    if model._name in ("stock.scrap","mrp.production") and n!="write":
                        print(source[:6500])
                except (TypeError,OSError):
                    print("METHOD_SOURCE_UNAVAILABLE:",model._name,n)
    # Existing form buttons and role ACL, not a synthetic privilege change.
    for xmlid in ("mrp.mrp_production_form_view","stock.stock_scrap_form_view2"):
        view=env.ref(xmlid)
        doc=view._get_combined_arch()
        if isinstance(doc,(str,bytes)):
            doc=etree.fromstring(doc.encode() if isinstance(doc,str) else doc)
        for node in doc.xpath("//button"):
            if "scrap" in (node.get("name") or "").lower() or node.get("name") in ("action_validate","do_scrap"):
                print("NATIVE_BUTTON:",xmlid,dict(node.attrib))
    for acl in env["ir.model.access"].sudo().search([("model_id.model","=","stock.scrap")]):
        print("SCRAP_ACL:",acl.group_id.display_name,acl.perm_read,acl.perm_create,acl.perm_write,acl.perm_unlink)
    for rule in env["ir.rule"].sudo().search([("model_id.model","=","stock.scrap")]):
        print("SCRAP_RULE:",rule.name,rule.domain_force,rule.perm_create,rule.perm_write)
    for loc in env["stock.location"].sudo().search([("usage","=","inventory")],limit=30):
        print("INVENTORY_LOSS_LOCATION:",loc.id,loc.complete_name,loc.company_id.id,
              "SCRAP_FLAG:",getattr(loc,"scrap_location","FIELD_NOT_PRESENT"))
    for batch in Batch.search([("ya_pp1_design_b_snapshot","!=",False)]):
        finals=Final.search([("batch_id","=",batch.id)])
        waves=(("MO1",batch.line_ids.mapped("mo_id")),("MO2",finals.line_ids.mapped("mo_id")))
        print("BATCH:",batch.id,str(batch.delivery_date),batch.slot,batch.state,
              "FG1:",len(batch.ya_fg_transfer_ids),"FG2:",len(finals.line_ids.ya_mo2_fg_picking_ids),
              "DO:",len(batch.ya_store_delivery_ids))
        for wave,mos in waves:
            scraps=S.search([("production_id","in",mos.ids)]) if mos else S.browse()
            print("WAVE:",wave,"MOS:",len(mos),"LINKED_SCRAPS:",len(scraps))
            for s in scraps:
                print("SCRAP_EVIDENCE:",s.id,s.production_id.name,s.state,s.product_id.default_code,
                      s.scrap_qty,s.product_uom_id.name,s.location_id.complete_name,
                      s.scrap_location_id.complete_name,str(s.date_done))
                for m in s.move_ids:
                    print("SCRAP_MOVE:",m.id,m.state,m.quantity,m.production_id.id,
                          m.raw_material_production_id.id,m.location_id.complete_name,
                          m.location_dest_id.complete_name,
                          "IN_MO_FINISHED_MOVES:",m.id in s.production_id.move_finished_ids.ids)
    print("SCRAP_TOTAL:",S.search_count([]),"DONE:",S.search_count([("state","=","done")]))
    print("NATIVE_MO_SCRAP_SCHEMA_READONLY_PASS")
finally:
    env.cr.rollback()
    print("DB_MUTATIONS: NONE (READ_ONLY)")
