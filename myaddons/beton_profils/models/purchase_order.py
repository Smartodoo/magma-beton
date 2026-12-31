from odoo import api, fields, models
from odoo.exceptions import UserError

VALIDES = ('purchase', 'done')
MSG_VALIDATION = "La validation d'une demande d'achat est réservée à l'acheteur."
MSG_VALIDEE = "Cette demande est déjà validée : seul l'acheteur peut la modifier."

MSG_CREATION = "Votre profil permet de créer un bon d'achat, pas de le modifier ensuite."
MSG_FOURNISSEUR = "Vous n'êtes pas autorisé à gérer les achats de ce fournisseur : %s"


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    beton_peut_valider = fields.Boolean(compute='_compute_beton_peut_valider')

    @api.depends('partner_id')
    @api.depends_context('uid')
    def _compute_beton_peut_valider(self):
        for order in self:
            order.beton_peut_valider = order._beton_fournisseur_autorise(order.partner_id)

    def _beton_fournisseur_autorise(self, partner):
        """Fournisseur que l'utilisateur peut valider (liste vide : tous)."""
        autorises = self.env.user.sudo().beton_fournisseur_valide_ids
        return not autorises or partner.sudo().commercial_partner_id in autorises.commercial_partner_id

    def _beton_check_fournisseur(self):
        if self.env.su:
            return
        refuses = self.filtered(lambda o: not o._beton_fournisseur_autorise(o.partner_id))
        if refuses:
            raise UserError(MSG_FOURNISSEUR % ', '.join(refuses.partner_id.mapped('display_name')))

    def _beton_limite(self):
        if self.env.su:
            return False
        profils = self.env.user._beton_profils()
        return bool({'commerciale', 'centraliste'} & set(profils)) and 'acheteur' not in profils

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
        if vals.get('state') in VALIDES + ('to approve',):
            self._beton_check_fournisseur()
        res = super().write(vals)
        if 'partner_id' in vals:
            # Un achat ne passe pas à un fournisseur non autorisé
            self._beton_check_fournisseur()
        return res

    def button_confirm(self):
        if self._beton_limite():
            raise UserError(MSG_VALIDATION)
        self._beton_check_fournisseur()
        return super().button_confirm()

    def button_approve(self, force=False):
        if self._beton_limite():
            raise UserError(MSG_VALIDATION)
        self._beton_check_fournisseur()
        return super().button_approve(force=force)


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    def _compute_forecasted_issue(self):
        # Alerte de stock prévisionnel : elle lit les formules, fermées au caissier
        if not self.env.su and self.env.user._beton_profils() == ('caissier',):
            self.forecasted_issue = False
            return
        super()._compute_forecasted_issue()

    def _beton_check_non_validee(self):
        orders = self.order_id
        if orders._beton_limite() and any(o.state in VALIDES for o in orders):
            raise UserError(MSG_VALIDEE)

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._beton_check_non_validee()
        if not self.env.su and self.env.user._beton_est_centraliste_seul() and any(
                order.create_date < self.env.cr.now() for order in lines.order_id):
            # Création seulement : les lignes sont saisies avec le bon, pas après
            raise UserError(MSG_CREATION)
        return lines

    def write(self, vals):
        if {'product_id', 'product_qty', 'product_uom', 'price_unit', 'discount',
                'taxes_id', 'order_id'} & set(vals):
            self._beton_check_non_validee()
        return super().write(vals)

    def unlink(self):
        self._beton_check_non_validee()
        return super().unlink()
