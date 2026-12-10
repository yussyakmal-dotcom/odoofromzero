#!/usr/bin/env bash
# Test the new read-only Fase2 source adapter in a fresh native rollback
# fixture. Load repository source only in the Odoo shell process, not live.
set -Eeuo pipefail
[[ "$(hostname -s)" == "odoo19c" ]] || { echo "STOP_WRONG_DEV_HOST"; exit 1; }
cd "$(dirname "$0")/.."
sudo -v
python3 - <<'PY' | sudo -u odoo19 env YA_ROLLBACK_MO_SCRAP_TEST=YES /opt/odoo19/venv/bin/python3 /opt/odoo19/odoo/odoo-bin shell -c /etc/odoo19.conf -d erp-yussyakmal-mrp-test-RO_SO --no-http
from pathlib import Path
root=Path.cwd()
base=root/"addons/ya_sale_production_capacity/models"
package="odoo.addons.ya_sale_production_capacity.models"
fixture=(root/"script/test_fase2_mo_scrap_native_rollback.py").read_text()
# Read exact reviewed sources as Feri, rather than requiring Odoo's service
# account to traverse the repository in Feri's home. No live files copied.
prelude="import sys, types\n"
for name in ("mo_scrap_reconciliation_rules","mo_scrap_native_source"):
    code=(base/(name+".py")).read_text()
    compile(code,name+".py","exec")
    fullname=package+"."+name
    prelude+=f"_module=types.ModuleType({fullname!r})\n_module.__package__={package!r}\nsys.modules[{fullname!r}]=_module\nexec(compile({code!r},{name+'.py'!r},'exec'),_module.__dict__)\n"
hook='''    from odoo.addons.ya_sale_production_capacity.models.mo_scrap_native_source import (
        read_mo_scrap_proof, read_kitchen_scrap_entitlement)
    from odoo.addons.ya_sale_production_capacity.models.pp1_native_sources import PP1SourceError
    facts={}
    forecasts={r["product_id"]:r for r in pp2["sku_forecasts"]}
    for native in mos:
        pid=native.product_id.id
        wave="MO1" if native.id==mo.id else "MO2"
        planned=forecasts[pid]["preexisting_mo1_qty"] if wave=="MO1" else lines.filtered(lambda l:l.mo_id.id==native.id).qty_mo2
        data=read_mo_scrap_proof(native,planned)
        facts[(wave,pid)]=data
        print("NATIVE_SCRAP_SOURCE_PROOF:",wave,native.name,data)
    assert facts[("MO1",product.id)]["net_entitlement"]==249
    assert facts[("MO2",product.id)]["net_entitlement"]==248
    assert facts[("MO2",second_product.id)]["net_entitlement"]==250
    for data in facts.values():
        assert data["finished"]==250 and not data["pck_scrap_proofs"]
    totals=read_kitchen_scrap_entitlement([facts[("MO1",product.id)],facts[("MO2",product.id)]],env)
    assert totals["transfer_qty"]==497
    assert read_kitchen_scrap_entitlement([facts[("MO2",second_product.id)]],env)["transfer_qty"]==250
    print("NATIVE_SAME_SKU_MO1_MO2_ENTITLEMENT:",totals)
    # A wrong frozen plan may never be accepted.
    reject(lambda:read_mo_scrap_proof(mo,251),PP1SourceError,"planned quantity changed")
    # A pending native scrap is an unresolved document, not a posted loss.
    # Test this gate without modifying a Done record.
    draft=remember(mo.env["stock.scrap"].create({
        "production_id":mo.id,"company_id":company.id,"product_id":product.id,
        "product_uom_id":product.uom_id.id,"scrap_qty":1,
        "location_id":mo.location_dest_id.id,"scrap_location_id":loss.id,
        "should_replenish":False}))
    assert draft.state=="draft"
    reject(lambda:read_mo_scrap_proof(mo,250),PP1SourceError,"Pending FG scrap")
    draft.unlink()
    assert read_mo_scrap_proof(mo,250)["net_entitlement"]==249
    print("NATIVE_SCRAP_SOURCE_GATES_PASS")
'''
needle="    success=True\nfinally:"
assert fixture.count(needle)==1,"Fixture contract changed"
fixture=fixture.replace(needle,hook+needle)
fixture=fixture.replace("NATIVE_MO1_MO2_SCRAP_ROLLBACK_PASS","NATIVE_MO_SCRAP_SOURCE_RECONCILIATION_PASS")
compile(prelude+fixture,"scrap_source_fixture","exec")
print(prelude+fixture)
PY
