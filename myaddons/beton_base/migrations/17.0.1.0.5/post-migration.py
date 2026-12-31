from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Complète les fiches enregistrées sans leurs lignes de matières premières."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['beton.cout.revient'].search([('matiere_ligne_ids', '=', False)])._compute_matiere_ligne_ids()
