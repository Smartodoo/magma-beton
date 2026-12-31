from odoo import api, models
from odoo.exceptions import UserError

MSG_NOTE = ("Ouvrez la note de frais et utilisez « Enregistrer un paiement » : "
            "la note sera soldée en même temps que la caisse.")


class BetonCaisseExpense(models.Model):
    _inherit = 'beton.caisse.expense'

    def _beton_check_note(self):
        # Un décaissement saisi à la main ne solderait pas la note
        if not self.env.su and 'caissier' in self.env.user._beton_profils() and any(
                rec.expense_sheet_id and not rec.sudo().payment_id for rec in self):
            raise UserError(MSG_NOTE)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._beton_check_note()
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'expense_sheet_id' in vals:
            self._beton_check_note()
        return res

    def action_approve(self):
        self._beton_check_note()
        return super().action_approve()


class BetonRegisterPaymentWizard(models.TransientModel):
    _inherit = 'beton.register.payment.wizard'

    def action_register_payment(self):
        """La commerciale règle les ventes et achats confirmés, le caissier aussi,
        ainsi que les notes de frais approuvées. Les valeurs reçues de l'écran ne
        font pas foi, tout est revérifié sur le document. sudo() conserve le nom."""
        self.ensure_one()
        user = self.env.user
        commerciale = user._beton_est_commerciale_seule()
        caissier = 'caissier' in user._beton_profils()
        if self.env.su or not (commerciale or caissier):
            return super().action_register_payment()
        sudo = commerciale
        if self.payment_type == 'sale':
            order, states = self.sale_order_id, ('sale', 'done')
        elif self.payment_type == 'purchase':
            order, states = self.purchase_order_id, ('purchase', 'done')
        elif self.payment_type == 'expense_sheet' and caissier:
            order, states = self.expense_sheet_id, ('approve', 'post', 'done')
            # La comptabilité est fermée au caissier : sudo après contrôle de sa caisse
            self.cashbox_id.check_access_rights('write')
            self.cashbox_id.check_access_rule('write')
            sudo = True
        else:
            raise UserError("Votre profil permet de payer uniquement les ventes et les achats.")
        order.check_access_rights('read')
        order.check_access_rule('read')
        if not order or order.state not in states:
            raise UserError("Le document doit être confirmé ou approuvé avant d'enregistrer un paiement.")
        if self.payment_type == 'expense_sheet' and self.montant <= 0:
            raise UserError("Le montant doit être supérieur à zéro.")
        if order.currency_id.compare_amounts(self.montant, order.beton_amount_residual) > 0:
            raise UserError("Le montant dépasse le reste à payer (%s)." % order.beton_amount_residual)
        wizard = (self.sudo() if sudo else self).with_context(beton_force_approve=False)
        return super(BetonRegisterPaymentWizard, wizard).action_register_payment()
