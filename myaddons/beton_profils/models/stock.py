from odoo import api, models
from odoo.exceptions import UserError

MSG_STOCK = "Votre profil ne permet pas de modifier le stock."


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _beton_stock_interdit(self):
        """Profil limité sans accès à l'inventaire (seule la commerciale l'a)."""
        profils = self._beton_profils()
        return bool(profils) and 'commerciale' not in profils


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    @api.model
    def _is_inventory_mode(self):
        # Le mode inventaire d'Odoo écrit en superutilisateur : il contournerait
        # les droits d'accès.
        if self.env.user._beton_stock_interdit():
            return False
        return super()._is_inventory_mode()

    def action_apply_inventory(self):
        if self.env.user._beton_stock_interdit():
            raise UserError(MSG_STOCK)
        return super().action_apply_inventory()


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _beton_auto_validate(self, kind):
        # Validation automatique choisie par la société : indépendante du profil
        return super(StockPicking, self.sudo())._beton_auto_validate(kind)

    def button_validate(self):
        if not self.env.su and self.env.user._beton_stock_interdit():
            raise UserError(MSG_STOCK)
        return super().button_validate()
