"""One guarded native finished-good scrap entry for both MO1 and MO2.

Not a second inventory ledger. Only a DONE and untransferred finished output
in its exact kitchen location may be scrapped. The native stock.scrap action
posts the move to an inventory loss location. Operators provide quantity and
reason once; MO/product/source are derived and never user-chosen.
"""
from math import isfinite
from markupsafe import escape
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.addons.ya_store_ro.models.packing_lock import lock_ro_slot
from .pp1_native_sources import DB


def _can_scrap(env):
    return (env.user.has_group("mrp.group_mrp_user")
            or env.user.has_group("mrp.group_mrp_manager")
            or env.user.has_group("stock.group_stock_manager"))


def _capacity_batch(mo):
    """Identify ONE Design B batch via relation, never via MO origin text."""
    mo.ensure_one()
    if mo.env.cr.dbname != DB or not mo.company_id or mo.company_id != mo.env.company:
        return mo.env["ya.packing.batch"]
    Batch = mo.env["ya.packing.batch"].sudo()
    from_mo1 = Batch.search([("line_ids.mo_id", "=", mo.id)])
    from_mo2 = mo.env["ya.sale.mo2.release.line"].sudo().search([("mo_id", "=", mo.id)])
    if len(from_mo1) > 1 or len(from_mo2) > 1 or (from_mo1 and from_mo2):
        raise UserError(_("MO1/MO2 production identity is ambiguous."))
    batch = from_mo1 or from_mo2.finalization_id.batch_id
    if not batch or not batch.ya_pp1_design_b_snapshot:
        return Batch.browse()
    return batch


def _assert_scrap_allowed(mo):
    mo.ensure_one()
    if not _can_scrap(mo.env):
        raise UserError(_("Manufacturing operator/manager permission required."))
    batch = _capacity_batch(mo)
    if len(batch) != 1 or mo.state != "done":
        raise UserError(_("Scrap Produk Jadi hanya untuk MO1/MO2 Done."))
    lock_ro_slot(mo.env.cr, batch.delivery_date, batch.slot)
    mo.env.invalidate_all()
    batch._ya_pp1_frozen_facts()
    final = mo.env["ya.sale.mo2.finalization"].sudo().search([
        ("batch_id", "=", batch.id)])
    # MO1 can finish BEFORE PP2 finalization. Its kitchen FG scrap must
    # remain possible in that interval. MO2 itself requires a PP2 release.
    mo1 = bool(mo.ya_packing_batch_line_id
               and mo.ya_packing_batch_line_id.packing_batch_id == batch)
    mo2_lines = mo.env["ya.sale.mo2.release.line"].sudo().search([
        ("mo_id", "=", mo.id)])
    mo2 = bool(len(mo2_lines) == 1
               and len(final) == 1
               and mo2_lines.finalization_id == final
               and final.ya_pp2_design_b_snapshot)
    if not (mo1 or mo2):
        raise UserError(_("Bukti relasi native MO1/MO2 tidak sesuai batch."))
    if (batch.state != "production_ok"
            or len(final) > 1
            or (final and not final.ya_pp2_design_b_snapshot)
            or batch.ya_fg_transfer_ids
            or (final and final.line_ids.ya_mo2_fg_picking_ids)
            or batch.ya_store_delivery_ids
            or batch.ya_package_assembly_mo_ids
            or batch.allocation_ids):
        raise UserError(_(
            "FG scrap dapur harus selesai sebelum transfer ke Packing / Post Produksi."))
    excluded = {
        code.strip() for code in (
            mo.env["ir.config_parameter"].sudo().get_param(
                "ya_finished_packing_transfer.exclude_sku_codes", "11076"
            ) or ""
        ).split(",") if code.strip()
    }
    if (mo.company_id != mo.env.company or mo.location_dest_id.usage != "internal"
            or mo.location_dest_id != mo.picking_type_id.warehouse_id.lot_stock_id
            or mo.product_id.default_code in excluded
            or mo.product_id.tracking != "none"
            or not mo.product_id.is_storable):
        raise UserError(_("MO FG product/company/kitchen location unsupported."))
    return batch


class YaProductionFgScrapAccess(models.Model):
    _inherit = "mrp.production"

    ya_fg_can_scrap = fields.Boolean(compute="_compute_ya_fg_can_scrap")

    @api.depends("state", "ya_packing_batch_line_id")
    def _compute_ya_fg_can_scrap(self):
        for mo in self:
            mo.ya_fg_can_scrap = False
            if mo.state == "done" and _can_scrap(mo.env):
                try:
                    mo.ya_fg_can_scrap = bool(_capacity_batch(mo))
                except UserError:
                    mo.ya_fg_can_scrap = False

    def action_ya_fg_open_scrap_wizard(self):
        self.ensure_one()
        _assert_scrap_allowed(self)
        return {
            "type": "ir.actions.act_window",
            "name": _("Scrap Produk Jadi — %s") % self.name,
            "res_model": "ya.production.fg.scrap.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_production_id": self.id,
            },
        }


class YaProductionFgScrapWizard(models.TransientModel):
    _name = "ya.production.fg.scrap.wizard"
    _description = "YA MO1/MO2 Native Finished Goods Scrap"

    production_id = fields.Many2one(
        "mrp.production", required=True, readonly=True)
    product_id = fields.Many2one(
        related="production_id.product_id", readonly=True)
    location_id = fields.Many2one(
        related="production_id.location_dest_id", readonly=True)
    scrap_qty = fields.Float(
        string="Qty Rusak", required=True, digits="Product Unit")
    reason = fields.Char(string="Alasan Kerusakan", required=True)

    def action_post_native_scrap(self):
        self.ensure_one()
        mo = self.production_id
        with self.env.cr.savepoint():
            _assert_scrap_allowed(mo)
            qty = self.scrap_qty
            if not self.reason or not self.reason.strip():
                raise UserError(_("Alasan kerusakan wajib diisi."))
            if not isfinite(qty) or qty <= 0 or abs(qty - round(qty)) > 1e-7:
                raise UserError(_("Qty scrap harus bilangan bulat positif."))
            qty = int(round(qty))
            finished = mo.move_finished_ids.filtered(
                lambda m: m.product_id == mo.product_id
                and m.state == "done"
                and m.location_dest_id == mo.location_dest_id)
            if not finished:
                raise UserError(_("Tidak ada finished stock move Done untuk MO."))
            total = sum(m.product_uom._compute_quantity(
                m.quantity, mo.product_id.uom_id, round=False)
                for m in finished)
            previous_scrap = mo._ya_fg_done_kitchen_scrap_qty()
            if qty > total - previous_scrap + 1e-7:
                raise UserError(_("Scrap melebihi output native MO yang masih tersedia."))
            quants = self.env["stock.quant"].sudo().search([
                ("company_id", "=", mo.company_id.id),
                ("product_id", "=", mo.product_id.id),
                ("location_id", "=", mo.location_dest_id.id),
                ("lot_id", "=", False),
                ("package_id", "=", False),
                ("owner_id", "=", False),
            ])
            physical = sum(quants.mapped("quantity"))
            reserved = sum(quants.mapped("reserved_quantity"))
            if reserved > physical or qty > physical - reserved + 1e-7:
                raise UserError(_("Stok dapur bebas tidak cukup untuk native scrap."))
            # Only scope-validated values are escalated. Never sudo an
            # arbitrary product/source chosen by an operator.
            Scrap = self.env["stock.scrap"].sudo().with_company(mo.company_id)
            scrap = Scrap.create({
                "production_id": mo.id,
                "product_id": mo.product_id.id,
                "product_uom_id": mo.product_id.uom_id.id,
                "company_id": mo.company_id.id,
                "location_id": mo.location_dest_id.id,
                "scrap_qty": qty,
                "origin": mo.name,
                "should_replenish": False,
            })
            result = scrap.action_validate()
            if result is not True or scrap.state != "done":
                raise UserError(_("Scrap native belum Done; transaksi dibatalkan."))
            scrap.message_post(
                body=_("YA FG Scrap MO: %(mo)s — Alasan: %(reason)s",
                       mo=escape(mo.name), reason=escape(self.reason.strip())))
            if mo._ya_fg_done_kitchen_scrap_qty() < previous_scrap + qty:
                raise UserError(_("Native scrap evidence not linked to MO."))
        return {"type": "ir.actions.act_window_close"}
