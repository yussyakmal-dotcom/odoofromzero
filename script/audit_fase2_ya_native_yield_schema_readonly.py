"""READ ONLY: inspect Odoo 19 native scrap and MO yield contracts on DEV.

Usage (AFTER verifying hostname/service/database on development server):
sudo -u <odoo_user> <venv>/bin/python3 <odoo-bin> shell -c <config> \
  -d <SAFE_DEVELOPMENT_CLONE_DB> --no-http < script/audit_fase2_ya_native_yield_schema_readonly.py

Do not run on UAT erp-19632 or production. No records are modified.
"""
import socket

print("MODE: READ_ONLY_DEV_NATIVE_YIELD_SCHEMA")
print("HOSTNAME:", socket.gethostname())
print("DATABASE:", env.cr.dbname)

for model_name, names in {
    "stock.scrap": (
        "production_id", "product_id", "scrap_qty", "product_uom_id",
        "location_id", "scrap_location_id", "state", "origin", "move_id",
        "company_id", "date_done", "name", "lot_id",
    ),
    "mrp.production": (
        "product_id", "product_qty", "product_uom_id", "qty_producing",
        "move_finished_ids", "move_raw_ids", "scrap_ids", "date_finished",
        "ya_packing_batch_line_id", "state",
    ),
    "stock.move": (
        "production_id", "raw_material_production_id", "product_id",
        "product_uom", "product_uom_qty", "quantity", "picked",
        "move_line_ids", "state", "location_id", "location_dest_id",
    ),
}.items():
    try:
        model = env[model_name]
    except KeyError:
        print("MODEL_MISSING:", model_name)
        continue
    print("MODEL:", model_name)
    for name in names:
        f = model._fields.get(name)
        if not f:
            print("  FIELD_MISSING:", name)
        else:
            print("  FIELD:", name, "TYPE:", f.type,
                  "RELATION:", getattr(f, "comodel_name", None),
                  "STORED:", f.store)
    for method in ("action_scrap", "action_validate", "action_open_scrap",
                   "button_mark_done", "_action_done"):
        if hasattr(model, method):
            print("  METHOD_PRESENT:", method)

mod = env["ir.module.module"].sudo().search([
    ("name", "in", ["mrp", "stock", "ya_sale_production_capacity", "ya_finished_packing_transfer"])
])
for m in mod:
    print("MODULE:", m.name, m.state, m.installed_version)
env.cr.rollback()
print("READ_ONLY_DEV_NATIVE_YIELD_SCHEMA_COMPLETE")
