from odoo import api, models

# Boutons retirés des écrans : (profil, modèle) -> noms
BOUTONS = {
    ('commerciale', 'purchase.order'): {
        'button_confirm', 'button_approve', 'button_done', 'button_unlock',
        'action_create_invoice'},
    ('commerciale', 'product.template'): {
        'action_update_quantity_on_hand', 'action_product_replenish'},
    ('commerciale', 'product.product'): {
        'action_update_quantity_on_hand', 'action_product_replenish'},
    ('acheteur', 'purchase.order'): {'action_create_invoice'},
    ('acheteur', 'stock.picking'): {'button_validate'},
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
            # Consultation seule : aucun bouton d'action dans l'en-tête
            buttons += [b for b in arch.iterfind('.//header//button') if b not in buttons]
        for button in buttons:
            button.getparent().remove(button)
        return arch, view
