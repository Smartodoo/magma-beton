from odoo import api, models

# Boutons retirés des écrans : (profil, modèle) -> noms
BOUTONS = {
    ('commerciale', 'purchase.order'): {
        'button_confirm', 'button_approve', 'button_done', 'button_unlock',
        'action_create_invoice'},
    ('commerciale', 'mrp.production'): {
        'button_mark_done', 'action_serial_mass_produce_wizard'},
    ('acheteur', 'purchase.order'): {'action_create_invoice'},
    ('acheteur', 'stock.picking'): {'button_validate'},
    ('centraliste', 'mrp.production'): {
        'action_creer_vente', 'action_creer_confirmer_vente',
        'button_scrap', 'button_unbuild'},
}


class Base(models.AbstractModel):
    _inherit = 'base'

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (self.env.user._beton_profils(),)

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        profils = self.env.user._beton_profils()
        if not profils or view_type not in ('form', 'tree', 'kanban'):
            return arch, view
        hidden = set.intersection(*(
            BOUTONS.get((p, self._name), set()) for p in profils))
        buttons = [b for b in arch.iter('button') if b.get('name') in hidden]
        if not self.check_access_rights('write', raise_exception=False):
            # Consultation seule : pas de bouton d'action dans l'en-tête
            # (sauf le paiement en caisse, réservé par ses groupes)
            buttons += [b for b in arch.iterfind('.//header//button')
                        if b not in buttons and b.get('name') != 'action_register_beton_payment']
        for button in buttons:
            button.getparent().remove(button)
        return arch, view
