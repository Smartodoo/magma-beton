from odoo import api, models
from odoo.exceptions import UserError

VALIDES = ('purchase', 'done')
MSG_VALIDATION = "La validation d'une demande d'achat est réservée à l'acheteur."
MSG_VALIDEE = "Cette demande est déjà validée : seul l'acheteur peut la modifier."


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def _beton_limite(self):
        return not self.env.su and self.env.user._beton_est_commerciale_seule()

    @api.model_create_multi
    def create(self, vals_list):
        if self._beton_limite() and any(
                v.get('state', 'draft') not in ('draft', 'sent') for v in vals_list):
            raise UserError(MSG_VALIDATION)
        return super().create(vals_list)

    def write(self, vals):
        if self._beton_limite():
            if vals.get('state') in VALIDES + ('to approve',):
                raise UserError(MSG_VALIDATION)
            if {'state', 'partner_id', 'currency_id'} & set(vals) and any(
                    order.state in VALIDES for order in self):
                raise UserError(MSG_VALIDEE)
        return super().write(vals)

    def button_confirm(self):
        if self._beton_limite():
            raise UserError(MSG_VALIDATION)
        return super().button_confirm()

    def button_approve(self, force=False):
        if self._beton_limite():
            raise UserError(MSG_VALIDATION)
        return super().button_approve(force=force)


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    def _beton_check_non_validee(self):
        orders = self.order_id
        if orders._beton_limite() and any(o.state in VALIDES for o in orders):
            raise UserError(MSG_VALIDEE)

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._beton_check_non_validee()
        return lines

    def write(self, vals):
        if {'product_id', 'product_qty', 'product_uom', 'price_unit', 'discount',
                'taxes_id', 'order_id'} & set(vals):
            self._beton_check_non_validee()
        return super().write(vals)

    def unlink(self):
        self._beton_check_non_validee()
        return super().unlink()
