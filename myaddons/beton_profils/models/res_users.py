from odoo import models, tools

PROFILS = ('commerciale', 'acheteur', 'centraliste')


class ResUsers(models.Model):
    _inherit = 'res.users'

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
