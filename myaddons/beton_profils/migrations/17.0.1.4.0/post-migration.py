from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """Le groupe caisse « Lecture seule » bloque aussi l'assistant de paiement :
    la commerciale a maintenant ses propres droits de lecture. Odoo n'enlève pas
    aux utilisateurs un groupe qui n'est plus impliqué."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    users = env.ref('beton_profils.group_commerciale').with_context(active_test=False).users
    env.ref('beton_caisse.group_beton_caisse_lecture_seule').write(
        {'users': [(3, user.id) for user in users]})
