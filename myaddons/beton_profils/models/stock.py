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


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _beton_check_programme(self):
        """Le centraliste ne touche qu'aux mouvements des programmes."""
        if self.env.su or not self.env.user._beton_est_centraliste_seul():
            return
        if any(not (m.raw_material_production_id or m.production_id) for m in self):
            raise UserError(MSG_STOCK)

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        moves._beton_check_programme()
        return moves

    def write(self, vals):
        self._beton_check_programme()
        res = super().write(vals)
        self._beton_check_programme()
        return res

    def unlink(self):
        self._beton_check_programme()
        return super().unlink()


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    def _beton_check_programme(self):
        if self.env.su or not self.env.user._beton_est_centraliste_seul():
            return
        if any(not line.move_id for line in self):
            raise UserError(MSG_STOCK)
        self.move_id._beton_check_programme()

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._beton_check_programme()
        return lines

    def write(self, vals):
        self._beton_check_programme()
        res = super().write(vals)
        self._beton_check_programme()
        return res

    def unlink(self):
        self._beton_check_programme()
        return super().unlink()
