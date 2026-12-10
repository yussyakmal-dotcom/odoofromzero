"""Native evidence for kitchen finished-good scrap linked to MO1/MO2.

Odoo 19 MRP stock.scrap.production_id points to the MO. The DONE scrap
stock.move must have exact kitchen destination-of-production as its source.
Production input/material scrap, post-PCK scrap, other products and other
MOs must never be subtracted from this kitchen finished-good handoff.

This helper does not read global stock as a per-slot entitlement and writes
nothing to production, scrap or stock. Used by MO1, MO2 and Final Packing.
"""
from odoo import models, _
from odoo.exceptions import UserError


class YaFinishedYieldEvidence(models.Model):
    _inherit = "mrp.production"

    def _ya_fg_done_kitchen_scrap_qty(self):
        self.ensure_one()
        product = self.product_id
        kitchen = self.location_dest_id
        qty = 0.0
        # The MO native scrap relation prevents claiming another MO's scrap.
        # Packing Admin and production users may read the MO without
        # stock.scrap ACL. Read the scoped native evidence as sudo only;
        # never sudo the caller's write or the handoff validation action.
        for scrap in self.sudo().scrap_ids:
            if scrap.product_id != product or scrap.location_id != kitchen:
                continue
            if (scrap.state != "done" or scrap.company_id != self.company_id
                    or scrap.scrap_location_id.usage != "inventory"):
                raise UserError(_("Native kitchen finished-goods scrap is inconsistent: %s")
                                % scrap.name)
            moves = scrap.move_ids
            if not moves or any(
                    m.state != "done" or m.product_id != product
                    or m.company_id != self.company_id
                    or m.location_id != kitchen
                    or m.location_dest_id != scrap.scrap_location_id
                    for m in moves):
                raise UserError(_("Native scrap move is incomplete or misrouted: %s")
                                % scrap.name)
            actual = sum(
                m.product_uom._compute_quantity(m.quantity, product.uom_id, round=False)
                for m in moves
            )
            recorded = scrap.product_uom_id._compute_quantity(
                scrap.scrap_qty, product.uom_id, round=False)
            if actual <= 0 or abs(actual - recorded) > 1e-7:
                raise UserError(_("Native scrap done quantity differs: %s") % scrap.name)
            qty += actual
        if qty < 0 or abs(qty - round(qty)) > 1e-7:
            raise UserError(_("Non-whole native kitchen finished-goods scrap: %s")
                            % self.name)
        return int(round(qty))
