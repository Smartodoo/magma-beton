from odoo import api, models
from odoo.exceptions import UserError

MSG_INVENTAIRE = "Le stock est en lecture seule pour votre profil."
MSG_TERMINE = "Ce transfert est terminé : ses quantités ne sont plus modifiables."


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    @api.model
    def _is_inventory_mode(self):
        # Le mode inventaire d'Odoo écrit en superutilisateur : il contournerait
        # les droits d'accès.
        if self.env.user._beton_profils():
            return False
        return super()._is_inventory_mode()

    def action_apply_inventory(self):
        if self.env.user._beton_profils():
            raise UserError(MSG_INVENTAIRE)
        return super().action_apply_inventory()


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _beton_auto_validate(self, kind):
        # Validation automatique choisie par la société : indépendante du profil
        return super(StockPicking, self.sudo())._beton_auto_validate(kind)

    def button_validate(self):
        profils = () if self.env.su else self.env.user._beton_profils()
        if profils:
            if 'commerciale' not in profils:
                raise UserError("Votre profil ne permet pas de valider les transferts.")
            for picking in self:
                code = picking.picking_type_code
                lie = (picking.purchase_id or picking.sale_id
                       or picking.move_ids.origin_returned_move_id)
                if code not in ('incoming', 'outgoing') or (code == 'incoming' and not lie):
                    raise UserError(
                        "Votre profil permet de valider uniquement les livraisons et les "
                        "réceptions liées à un achat : %s" % picking.display_name)
        return super().button_validate()


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    def _beton_check_non_termine(self):
        if (not self.env.su and self.env.user._beton_profils()
                and any(line.move_id.state == 'done' for line in self)):
            raise UserError(MSG_TERMINE)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and self.env.user._beton_profils():
            moves = self.env['stock.move'].browse(
                [v['move_id'] for v in vals_list if v.get('move_id')])
            if any(v.get('state') == 'done' for v in vals_list) or any(
                    move.state == 'done' for move in moves):
                raise UserError(MSG_TERMINE)
        return super().create(vals_list)

    def write(self, vals):
        if {'quantity', 'product_id', 'product_uom_id', 'location_id',
                'location_dest_id', 'lot_id', 'package_id', 'owner_id'} & set(vals):
            self._beton_check_non_termine()
        return super().write(vals)
