from odoo import api, models, tools

W, C, U = 'write', 'create', 'unlink'
ALL = (W, C, U)

# Droits retirés à chaque profil, en plus des droits de ses groupes Odoo.
# Le préfixe « beton. » couvre tous les modèles spécifiques, ouverts en écriture
# à tous les employés par beton_base.
INTERDITS = {
    'commerciale': {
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
        'mrp.bom': ALL,
        'purchase.order': (W, U),
        'purchase.order.line': (W, U),
        'res.partner': ALL,
    },
    'caissier': {
        'res.partner': (U,),
        # Donnés par le groupe « Notes de frais », inutiles à la caisse
        'account.analytic.line': ALL,
        'mail.activity.type': ALL,
    },
}
# Modèles béton nécessaires au travail de chaque profil
BETON_AUTORISES = {
    'commerciale': {
        'beton.transport.ligne',      # camions du programme
        'beton.annulation.wizard',    # annulation d'un programme
        'beton.motif.annulation',
        'beton.register.payment.wizard',  # paiement d'une vente ou d'un achat
        'beton.bon.sortie',           # créé à la confirmation d'une vente
    },
    'centraliste': {
        'beton.transport.ligne',      # camions du programme
        'beton.annulation.wizard',    # annulation d'un programme
        'beton.motif.annulation',
    },
    # Toute la caisse, dans les limites du groupe « Caissier » de beton_caisse
    'caissier': {
        'beton.cashbox',
        'beton.caisse.entry',
        'beton.caisse.expense',
        'beton.caisse.transfer',
        'beton.cashbox.recharge',
        'beton.caisse.globale',
        'beton.versement',
        'beton.cashbox.recharge.wizard',
        'beton.date.filter.wizard',
        'beton.globale.print.wizard',
        'beton.register.payment.wizard',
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
