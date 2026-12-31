from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Fiche chauffeur pour les conducteurs déjà saisis dans le parc auto."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['fleet.vehicle'].search([('driver_id', '!=', False)])._beton_creer_chauffeur()
