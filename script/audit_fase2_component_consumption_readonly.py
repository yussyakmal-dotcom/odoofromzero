"""Read-only audit of installed native consumption and BoM classification; DEV only."""
import socket
import inspect
from collections import defaultdict, Counter

assert socket.gethostname().split(".")[0] == "odoo19c", "STOP_WRONG_HOST"
assert env.cr.dbname == "erp-yussyakmal-mrp-test-RO_SO", "STOP_WRONG_DB"
env.cr.rollback()
env.invalidate_all(flush=False)
env.cr.execute("SET TRANSACTION READ ONLY")
env.cr.execute("SHOW transaction_read_only")
assert env.cr.fetchone()[0] == "on"
print("MODE: READ_ONLY_COMPONENT_CONSUMPTION_DESIGN")
print("DATABASE:", env.cr.dbname)
try:
    for name, fields in {
        "mrp.bom.line": ("product_id", "product_qty", "product_uom_id", "operation_id", "manual_consumption"),
        "mrp.production": ("product_qty", "qty_producing", "qty_produced", "consumption", "move_raw_ids", "move_finished_ids", "backorder_sequence"),
        "stock.move": ("bom_line_id", "quantity", "product_uom_qty", "unit_factor", "should_consume_qty", "manual_consumption", "picked", "has_tracking", "value", "price_unit"),
        "product.category": ("property_cost_method", "property_valuation"),
        "product.product": ("standard_price", "tracking", "cost_method", "valuation"),
    }.items():
        model = env[name]
        for field in fields:
            f = model._fields.get(field)
            print("FIELD:", name, field, (f.type, f.store, f.readonly) if f else "MISSING")
    for name, methods in {
        "mrp.production": ("_set_qty_producing", "_change_producing", "_get_consumption_issues", "_get_moves_raw_values", "_get_move_raw_values", "_post_inventory", "button_mark_done", "_cal_price"),
        "stock.move": ("_compute_should_consume_qty", "_onchange_product_uom_qty", "_onchange_quantity", "_should_bypass_set_qty_producing", "_determine_is_manual_consumption", "_set_quantity_done", "_action_done"),
    }.items():
        for method in methods:
            for cls in type(env[name]).__mro__:
                fn = cls.__dict__.get(method)
                if not fn:
                    continue
                try:
                    print("METHOD:", name, method, inspect.getsourcefile(fn), inspect.getsourcelines(fn)[1], str(inspect.signature(fn)))
                except (TypeError, OSError, ValueError):
                    print("METHOD_SOURCE_UNAVAILABLE:", name, method)
    boms = env["mrp.bom"].sudo().search([("active","=",True),("company_id","in",[False]+env.companies.ids)])
    lines = boms.bom_line_ids
    print("BOM_TOTAL:", len(boms), "BOM_LINE_TOTAL:", len(lines))
    print("BOM_TYPE_COUNTS:", dict(Counter(boms.mapped("type"))))
    print("BOM_CONSUMPTION_POLICY_COUNTS:", dict(Counter(boms.mapped("consumption"))))
    cats = defaultdict(lambda: {"products": set(), "line_count":0, "samples":{}})
    for line in lines:
        p = line.product_id
        row = cats[p.categ_id.complete_name]
        row["products"].add(p.id)
        row["line_count"] += 1
        if len(row["samples"]) < 6:
            row["samples"][p.id] = (p.default_code, p.name)
    for cat,row in sorted(cats.items()):
        print("COMPONENT_CATEGORY:",cat,"SKU_COUNT:",len(row["products"]),"BOM_LINES:",row["line_count"],"SAMPLE:",list(row["samples"].values()))
    print("TRACKED_BOM_LINE_COUNT:",sum(l.product_id.tracking!="none" for l in lines))
    print("OPERATION_BOM_LINE_COUNT:",len(lines.filtered("operation_id")))
    mos = env["mrp.production"].sudo().search([("name","=","PST/MO/00054"),("company_id","in",env.companies.ids)])
    print("TARGET_MO_COUNT:",len(mos))
    for mo in mos:
        print("TARGET_MO:",mo.id,mo.name,mo.state,mo.product_id.default_code,"PLAN:",mo.product_qty,"PRODUCING:",mo.qty_producing,"PRODUCED:",mo.qty_produced,"BOM:",mo.bom_id.id,"POLICY:",mo.consumption,"SOURCE:",mo.location_src_id.complete_name)
        p=mo.product_id.with_company(mo.company_id)
        for f in ("cost_method","valuation","standard_price"):
            if f in p._fields:
                print("FG_COST_FIELD:",f,p[f])
        for move in mo.move_raw_ids.sorted("id"):
            p=move.product_id
            quants=env["stock.quant"].sudo().search([("company_id","=",mo.company_id.id),("location_id","=",move.location_id.id),("product_id","=",p.id)])
            print("TARGET_RAW:",move.id,"SKU:",p.default_code,p.name,"CATEGORY:",p.categ_id.complete_name,
                  "BOM_LINE:",move.bom_line_id.id,"PLAN:",move.product_uom_qty,"CURRENT:",move.quantity,
                  "EXPECTED_NATIVE:",move.should_consume_qty,"UOM:",move.product_uom.name,
                  "MANUAL:",move.manual_consumption,"PICKED:",move.picked,"TRACKING:",p.tracking,
                  "PHYSICAL_BASE_UOM:",sum(quants.mapped("quantity")),"RESERVED_BASE_UOM:",sum(quants.mapped("reserved_quantity")),
                  "BASE_UOM:",p.uom_id.name)
    print("COMPONENT_CONSUMPTION_READONLY_PASS")
    print("BUSINESS_DATA_WRITES: NONE")
finally:
    env.cr.rollback()
