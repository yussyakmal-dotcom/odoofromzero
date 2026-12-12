"""Read-only metadata projection, not a new scheduling or posting engine.

No origin rewrite, stock changes, create/write/validate overrides, or new
business requirements. Stored computed fields permit native search/group-by.
"""
from odoo import api, fields, models
from odoo.addons.ya_store_ro.models.date_labels import format_ymondd
from .schedule_rules import resolve_schedule

SLOT_SELECTION = [
    ("S1", "S1 - 05.00 WIB"),
    ("S2", "S2 - 09.00 WIB"),
    ("S3", "S3 - 11.00 WIB"),
]
STATUS_SELECTION = [
    ("unlinked", "Tidak terkait jadwal YA"),
    ("ok", "Jadwal sesuai"),
    ("review", "Referensi perlu review"),
]
INVALID = (False, False)


def _batch_pair(batch, company):
    if len(batch) != 1:
        return INVALID
    if "company_id" in batch._fields and batch.company_id and batch.company_id != company:
        return INVALID
    return batch.delivery_date, batch.slot


def _final_pairs(final, company):
    if len(final) != 1:
        return [INVALID]
    if "company_id" in final._fields and final.company_id and final.company_id != company:
        return [INVALID]
    return [(final.delivery_date, final.slot), _batch_pair(final.batch_id, company)]


def _set_schedule(record, sources):
    day, slot, status = resolve_schedule(sources)
    record.ya_delivery_date = day
    record.ya_slot = slot
    record.ya_delivery_schedule_label = "%s %s" % (format_ymondd(day), slot) if day else False
    record.ya_delivery_schedule_status = status


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    ya_schedule_mo2_line_ids = fields.One2many(
        "ya.sale.mo2.release.line", "mo_id", readonly=True, copy=False)
    ya_delivery_date = fields.Date(
        string="Tanggal Kirim", compute="_compute_ya_delivery_schedule", store=True,
        index=True, readonly=True, copy=False, compute_sudo=True)
    ya_slot = fields.Selection(
        SLOT_SELECTION, string="Slot Pengiriman", compute="_compute_ya_delivery_schedule",
        store=True, index=True, readonly=True, copy=False, compute_sudo=True)
    ya_delivery_schedule_label = fields.Char(
        string="Jadwal Pengiriman", compute="_compute_ya_delivery_schedule", store=True,
        readonly=True, copy=False, compute_sudo=True)
    ya_delivery_schedule_status = fields.Selection(
        STATUS_SELECTION, compute="_compute_ya_delivery_schedule", store=True,
        readonly=True, copy=False, compute_sudo=True)

    @api.depends(
        "company_id",
        "ya_packing_batch_line_id.batch_id.delivery_date",
        "ya_packing_batch_line_id.batch_id.slot",
        "ya_package_assembly_batch_id.delivery_date",
        "ya_package_assembly_batch_id.slot",
        "ya_schedule_mo2_line_ids.finalization_id.delivery_date",
        "ya_schedule_mo2_line_ids.finalization_id.slot",
        "ya_schedule_mo2_line_ids.finalization_id.batch_id.delivery_date",
        "ya_schedule_mo2_line_ids.finalization_id.batch_id.slot",
    )
    def _compute_ya_delivery_schedule(self):
        for mo in self:
            sources = []
            if mo.ya_packing_batch_line_id:
                sources.append(_batch_pair(mo.ya_packing_batch_line_id.batch_id, mo.company_id))
            if mo.ya_package_assembly_batch_id:
                sources.append(_batch_pair(mo.ya_package_assembly_batch_id, mo.company_id))
            if mo.ya_schedule_mo2_line_ids:
                if len(mo.ya_schedule_mo2_line_ids) != 1:
                    sources.append(INVALID)
                else:
                    sources.extend(_final_pairs(
                        mo.ya_schedule_mo2_line_ids.finalization_id, mo.company_id))
            _set_schedule(mo, sources)


class StockPicking(models.Model):
    _inherit = "stock.picking"

    ya_schedule_customer_distribution_ids = fields.Many2many(
        "ya.final.packing.distribution", "ya_final_distribution_customer_rel",
        "picking_id", "distribution_id", readonly=True, copy=False)
    ya_delivery_date = fields.Date(
        string="Tanggal Kirim", compute="_compute_ya_delivery_schedule", store=True,
        index=True, readonly=True, copy=False, compute_sudo=True)
    ya_slot = fields.Selection(
        SLOT_SELECTION, string="Slot Pengiriman", compute="_compute_ya_delivery_schedule",
        store=True, index=True, readonly=True, copy=False, compute_sudo=True)
    ya_delivery_schedule_label = fields.Char(
        string="Jadwal Pengiriman", compute="_compute_ya_delivery_schedule", store=True,
        readonly=True, copy=False, compute_sudo=True)
    ya_delivery_schedule_status = fields.Selection(
        STATUS_SELECTION, compute="_compute_ya_delivery_schedule", store=True,
        readonly=True, copy=False, compute_sudo=True)

    @api.depends(
        "company_id",
        "ya_fg_batch_id.delivery_date", "ya_fg_batch_id.slot",
        "ya_mr_batch_id.delivery_date", "ya_mr_batch_id.slot",
        "ya_store_batch_id.delivery_date", "ya_store_batch_id.slot",
        "ya_store_stage",
        "ya_source_dispatch_id.company_id",
        "ya_source_dispatch_id.ya_store_batch_id.delivery_date",
        "ya_source_dispatch_id.ya_store_batch_id.slot",
        "ya_mr2_finalization_id.delivery_date", "ya_mr2_finalization_id.slot",
        "ya_mr2_finalization_id.batch_id.delivery_date", "ya_mr2_finalization_id.batch_id.slot",
        "ya_mo2_material_release_line_id.finalization_id.delivery_date",
        "ya_mo2_material_release_line_id.finalization_id.slot",
        "ya_mo2_material_release_line_id.finalization_id.batch_id.delivery_date",
        "ya_mo2_material_release_line_id.finalization_id.batch_id.slot",
        "ya_mo2_fg_release_line_id.finalization_id.delivery_date",
        "ya_mo2_fg_release_line_id.finalization_id.slot",
        "ya_mo2_fg_release_line_id.finalization_id.batch_id.delivery_date",
        "ya_mo2_fg_release_line_id.finalization_id.batch_id.slot",
        "ya_schedule_customer_distribution_ids.release_id.company_id",
        "ya_schedule_customer_distribution_ids.release_id.batch_id.delivery_date",
        "ya_schedule_customer_distribution_ids.release_id.batch_id.slot",
        "move_ids.sale_line_id.order_id.company_id",
        "move_ids.sale_line_id.order_id.ya_is_capacity_so",
        "move_ids.sale_line_id.order_id.ya_delivery_date",
        "move_ids.sale_line_id.order_id.ya_slot",
    )
    def _compute_ya_delivery_schedule(self):
        for picking in self:
            sources = []
            company = picking.company_id
            for batch in (picking.ya_fg_batch_id, picking.ya_mr_batch_id,
                          picking.ya_store_batch_id):
                if batch:
                    sources.append(_batch_pair(batch, company))
            for final in (picking.ya_mr2_finalization_id,
                          picking.ya_mo2_material_release_line_id.finalization_id,
                          picking.ya_mo2_fg_release_line_id.finalization_id):
                if final:
                    sources.extend(_final_pairs(final, company))
            if picking.ya_store_stage == "receipt":
                dispatch = picking.ya_source_dispatch_id
                sources.append(_batch_pair(dispatch.ya_store_batch_id, company)
                               if dispatch and dispatch.company_id == company else INVALID)
                if not picking.ya_store_batch_id:
                    sources.append(INVALID)
            distributions = picking.ya_schedule_customer_distribution_ids
            if distributions:
                if len(distributions) != 1:
                    sources.append(INVALID)
                else:
                    release = distributions.release_id
                    sources.append(_batch_pair(release.batch_id, company)
                                   if release.company_id == company else INVALID)
                orders = picking.move_ids.mapped("sale_line_id.order_id")
                if (len(orders) == 1 and orders.company_id == company
                        and orders.ya_is_capacity_so):
                    sources.append((orders.ya_delivery_date, orders.ya_slot))
                else:
                    sources.append(INVALID)
            _set_schedule(picking, sources)


class StockScrap(models.Model):
    _inherit = "stock.scrap"

    ya_delivery_date = fields.Date(
        string="Tanggal Kirim", compute="_compute_ya_delivery_schedule", store=True,
        index=True, readonly=True, copy=False, compute_sudo=True)
    ya_slot = fields.Selection(
        SLOT_SELECTION, string="Slot Pengiriman", compute="_compute_ya_delivery_schedule",
        store=True, index=True, readonly=True, copy=False, compute_sudo=True)
    ya_delivery_schedule_label = fields.Char(
        string="Jadwal Pengiriman", compute="_compute_ya_delivery_schedule", store=True,
        readonly=True, copy=False, compute_sudo=True)
    ya_delivery_schedule_status = fields.Selection(
        STATUS_SELECTION, compute="_compute_ya_delivery_schedule", store=True,
        readonly=True, copy=False, compute_sudo=True)

    @api.depends(
        "company_id",
        "production_id.company_id", "production_id.ya_delivery_date",
        "production_id.ya_slot", "production_id.ya_delivery_schedule_status",
        "picking_id.company_id", "picking_id.ya_delivery_date",
        "picking_id.ya_slot", "picking_id.ya_delivery_schedule_status",
    )
    def _compute_ya_delivery_schedule(self):
        for scrap in self:
            linked = [rec for rec in (scrap.production_id, scrap.picking_id) if rec]
            sources = []
            if any(rec.ya_delivery_schedule_status != "unlinked" for rec in linked):
                for rec in linked:
                    sources.append((rec.ya_delivery_date, rec.ya_slot)
                                   if rec.company_id == scrap.company_id
                                   and rec.ya_delivery_schedule_status == "ok" else INVALID)
            _set_schedule(scrap, sources)
