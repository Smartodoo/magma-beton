from odoo import api, fields, models, tools

PROFILS = ('commerciale', 'acheteur', 'centraliste', 'caissier')


class ResUsers(models.Model):
    _inherit = 'res.users'

    beton_fournisseur_valide_ids = fields.Many2many(
        'res.partner', 'beton_user_fournisseur_valide_rel', 'user_id', 'partner_id',
        string="Fournisseurs dont il peut valider les achats",
        domain="[('type_partenaire_beton', '=', 'fournisseur')]",
        help="Vide : aucune restriction. Sinon, l'utilisateur voit et valide uniquement "
             "les bons d'achat de ces fournisseurs.")

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        if any('beton_fournisseur_valide_ids' in vals for vals in vals_list):
            self.env.registry.clear_cache()
        return users

    def write(self, vals):
        res = super().write(vals)
        if 'beton_fournisseur_valide_ids' in vals:
            # Les règles d'accès aux achats, qui en dépendent, sont en cache
            self.env.registry.clear_cache()
        return res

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
