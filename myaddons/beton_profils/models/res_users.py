from odoo import fields, models, tools

PROFILS = ('commerciale', 'acheteur', 'centraliste', 'caissier')


class ResUsers(models.Model):
    _inherit = 'res.users'

    beton_fournisseur_valide_ids = fields.Many2many(
        'res.partner', 'beton_user_fournisseur_valide_rel', 'user_id', 'partner_id',
        string="Fournisseurs dont il peut valider les achats",
        domain="[('type_partenaire_beton', '=', 'fournisseur')]",
        help="Vide : aucune restriction. Sinon, l'utilisateur peut valider uniquement "
             "les bons d'achat de ces fournisseurs.")

    @tools.ormcache('self.id')
    def _beton_profils(self):
        """Profils limités de l'utilisateur (vide pour un administrateur)."""
        self.ensure_one()
        if self.has_group('base.group_system'):
            return ()
        return tuple(p for p in PROFILS if self.has_group('beton_profils.group_%s' % p))

    def _beton_est_commerciale_seule(self):
        """Vrai si les limites propres à la commerciale s'appliquent."""
        profils = self._beton_profils()
        return 'commerciale' in profils and 'acheteur' not in profils

    def _beton_est_centraliste_seul(self):
        """Vrai si les limites propres au centraliste s'appliquent."""
        return self._beton_profils() == ('centraliste',)
