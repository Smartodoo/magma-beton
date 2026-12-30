import re

from odoo import fields, models
from odoo.tools import html2plaintext


def _compact(text):
    """Lettres et chiffres seuls, pour comparer « 001 015 004 » et « 001015004 »."""
    return re.sub(r'[\W_]', '', text or '').lower()


class ResCompany(models.Model):
    _inherit = 'res.company'

    # Mêmes champs que l'onglet « Coordonnées Fiscales » du contact de la société
    rc = fields.Char(related='partner_id.rc', readonly=False)
    nif = fields.Char(related='partner_id.nif', readonly=False)
    nis = fields.Char(related='partner_id.nis', readonly=False)
    ai = fields.Char(related='partner_id.ai', readonly=False)

    def _beton_coordonnees_fiscales(self):
        """Ligne à imprimer sous le pied de page : les numéros renseignés, sauf
        ceux déjà écrits à la main dans le texte du pied de page."""
        self.ensure_one()
        pied = _compact(html2plaintext(self.report_footer or ''))
        return ' - '.join(
            '%s : %s' % (label, value)
            for label, value in (
                ('RC', self.rc), ('NIF', self.nif), ('NIS', self.nis), ('AI', self.ai))
            if _compact(value) and _compact(value) not in pied)
