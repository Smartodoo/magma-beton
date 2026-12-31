from odoo import models
from odoo.exceptions import UserError

A_PRODUIRE = ('confirmed', 'progress', 'to_close')


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    def _beton_sudo_centraliste(self, operation):
        """Le centraliste a l'accès complet aux programmes, mais pas aux stocks ni
        à la caisse que ces actions consultent : droits vérifiés, puis sudo()
        (qui conserve son nom dans l'historique)."""
        if self.env.su or not self.env.user._beton_est_centraliste_seul():
            return self
        self.check_access_rights(operation)
        self.check_access_rule(operation)
        return self.sudo()

    def action_confirm(self):
        return super(MrpProduction, self._beton_sudo_centraliste('write')).action_confirm()

    def action_cancel(self):
        return super(MrpProduction, self._beton_sudo_centraliste('write')).action_cancel()

    def button_mark_done(self):
        """La production est réservée au centraliste (et à l'administrateur).

        Le centraliste n'a pas les droits de stock : il peut seulement produire
        un programme confirmé. sudo() conserve son nom dans l'historique."""
        profils = () if self.env.su else self.env.user._beton_profils()
        if profils and 'centraliste' not in profils:
            raise UserError("La production est réservée au centraliste.")
        if profils != ('centraliste',):
            return super().button_mark_done()
        self.check_access_rights('read')
        self.check_access_rule('read')
        for production in self:
            if production.state not in A_PRODUIRE:
                raise UserError(
                    "Seul un programme confirmé et non terminé peut être produit : %s"
                    % production.display_name)
        return super(MrpProduction, self.sudo()).button_mark_done()


class MrpConsumptionWarning(models.TransientModel):
    _inherit = 'mrp.consumption.warning'

    def action_set_qty(self):
        # « Définir les quantités » écrit sur les composants du programme
        if not self.env.su and self.env.user._beton_profils() == ('centraliste',):
            productions = self.mrp_production_ids
            if any(p.state not in A_PRODUIRE for p in productions):
                raise UserError("Seul un programme confirmé et non terminé peut être produit.")
            return super(MrpConsumptionWarning, self.sudo()).action_set_qty()
        return super().action_set_qty()


class ChangeProductionQty(models.TransientModel):
    _inherit = 'change.production.qty'

    def change_prod_qty(self):
        # Quantité d'un programme confirmé : met aussi à jour les mouvements liés
        if self.mo_id._beton_sudo_centraliste('write').env.su:
            self = self.sudo()
        return super(ChangeProductionQty, self).change_prod_qty()


class BetonAnnulationWizard(models.TransientModel):
    _inherit = 'beton.annulation.wizard'

    def action_confirmer_annulation(self):
        # L'annulation remet aussi la vente liée en brouillon : le centraliste la
        # déclenche sans avoir accès aux ventes, donc sans ouvrir la vente ensuite
        if not self.production_id._beton_sudo_centraliste('write').env.su or self.env.su:
            return super().action_confirmer_annulation()
        super(BetonAnnulationWizard, self.sudo()).action_confirmer_annulation()
        return {'type': 'ir.actions.act_window_close'}
