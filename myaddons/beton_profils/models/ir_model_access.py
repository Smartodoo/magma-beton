from odoo import api, models, tools

W, C, U = 'write', 'create', 'unlink'
ALL = (W, C, U)

# Droits retirés à chaque profil, en plus des droits de ses groupes Odoo.
# Le préfixe « beton. » couvre tous les modèles spécifiques, ouverts en écriture
# à tous les employés par beton_base.
INTERDITS = {
    'commerciale': {
        'stock.quant': ALL,
        'stock.scrap': ALL,
        'stock.change.product.qty': ALL,
        'stock.inventory.adjustment.name': ALL,
        'stock.inventory.conflict': ALL,
        'stock.inventory.warning': ALL,
        'stock.request.count': ALL,
        'stock.warehouse.orderpoint': ALL,
        'stock.orderpoint.snooze': ALL,
        'stock.replenishment.option': ALL,
        'product.replenish': ALL,
        'mrp.unbuild': ALL,
        'account.move': ALL,
        'account.move.line': ALL,
        'res.partner': (U,),
    },
    'acheteur': {
        'purchase.order': (C, U),
        'account.move': ALL,
        'account.move.line': ALL,
        'stock.picking': (C, U),
        'res.partner': ALL,
    },
    'centraliste': {
        'mrp.production': ALL,
        'mrp.bom': ALL,
        'res.partner': ALL,
    },
}
# Modèles béton nécessaires au travail de la commerciale
BETON_AUTORISES = {
    'commerciale': {
        'beton.transport.ligne',      # camions du programme
        'beton.annulation.wizard',    # annulation d'un programme
        'beton.motif.annulation',
        'beton.bon.sortie',           # créé à la confirmation d'une vente
    },
}


class IrModelAccess(models.Model):
    _inherit = 'ir.model.access'

    @api.model
    @tools.ormcache('self.env.uid', 'mode')
    def _get_allowed_models(self, mode='read'):
        allowed = super()._get_allowed_models(mode)
        profils = self.env.user._beton_profils()
        if mode == 'read' or not profils:
            return allowed
        # Plusieurs profils : un droit n'est retiré que si tous l'interdisent
        refused = [
            {m for m in allowed
             if mode in INTERDITS[p].get(m, ())
             or (m.startswith('beton.') and m not in BETON_AUTORISES.get(p, ()))}
            for p in profils
        ]
        return allowed - frozenset(set.intersection(*refused))
