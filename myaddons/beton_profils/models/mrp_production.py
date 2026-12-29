from odoo import models
from odoo.exceptions import UserError


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    def button_mark_done(self):
        """La production est réservée au centraliste (et à l'administrateur).

        Le centraliste, en lecture seule, peut uniquement lancer la production
        d'un programme confirmé. sudo() conserve son nom dans l'historique."""
        profils = () if self.env.su else self.env.user._beton_profils()
        if profils and 'centraliste' not in profils:
            raise UserError("La production est réservée au centraliste.")
        if profils != ('centraliste',):
            return super().button_mark_done()
        self.check_access_rights('read')
        self.check_access_rule('read')
        for production in self:
            if production.state not in ('confirmed', 'progress', 'to_close'):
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
            if any(p.state not in ('confirmed', 'progress', 'to_close') for p in productions):
                raise UserError("Seul un programme confirmé et non terminé peut être produit.")
            return super(MrpConsumptionWarning, self.sudo()).action_set_qty()
        return super().action_set_qty()
