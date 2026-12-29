from odoo import models
from odoo.exceptions import UserError


class BetonRegisterPaymentWizard(models.TransientModel):
    _inherit = 'beton.register.payment.wizard'

    def action_register_payment(self):
        """La commerciale a la caisse en lecture : elle peut seulement régler un
        bon confirmé, via cet assistant. Les valeurs reçues de l'écran ne font
        pas foi, tout est revérifié sur le bon. sudo() conserve son nom."""
        self.ensure_one()
        if self.env.su or not self.env.user._beton_est_commerciale_seule():
            return super().action_register_payment()
        if self.payment_type == 'sale':
            order, states = self.sale_order_id, ('sale', 'done')
        elif self.payment_type == 'purchase':
            order, states = self.purchase_order_id, ('purchase', 'done')
        else:
            raise UserError("Votre profil permet de payer uniquement les ventes et les achats.")
        order.check_access_rights('read')
        order.check_access_rule('read')
        if not order or order.state not in states:
            raise UserError("Le bon doit être confirmé avant d'enregistrer un paiement.")
        if order.currency_id.compare_amounts(self.montant, order.beton_amount_residual) > 0:
            raise UserError("Le montant dépasse le reste à payer (%s)." % order.beton_amount_residual)
        wizard = self.sudo().with_context(beton_force_approve=False)
        return super(BetonRegisterPaymentWizard, wizard).action_register_payment()
