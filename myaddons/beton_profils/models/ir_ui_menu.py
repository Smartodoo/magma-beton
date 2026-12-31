from odoo import api, models, tools

# Menus visibles par profil (chaque menu inclut ses sous-menus et ses parents)
MENUS = {
    'commerciale': (
        'mail.menu_root_discuss',
        'sale.sale_order_menu',
        'sale.menu_sale_invoicing',
        'sale.product_menu_catalog',
        'sale.menu_sale_report',
        'contacts.res_partner_menu_contacts',
        'purchase.menu_procurement_management',
        'stock.menu_stock_root',
        'beton_base.beton_menu_fabrication',
        'beton_base.beton_menu_matieres',
        'beton_base.beton_menu_livraisons',
        'beton_base.beton_menu_commercial',
        'beton_caisse.menu_beton_caisse_entry',
        'beton_caisse.menu_beton_caisse_expense_purchase',
    ),
    'acheteur': (
        'mail.menu_root_discuss',
        'contacts.res_partner_menu_contacts',
        'purchase.menu_procurement_management',
    ),
    'centraliste': (
        'mail.menu_root_discuss',
        'beton_base.beton_menu_fabrication',
        'beton_base.beton_menu_clients',
        'beton_base.beton_menu_achats',
    ),
    'caissier': (
        'mail.menu_root_discuss',
        'contacts.res_partner_menu_contacts',
        'beton_caisse.menu_beton_caisse_root',
        'beton_profils.menu_depenses_caissier',
        'hr_expense.menu_hr_expense_report',
        'hr_expense.menu_hr_expense_reports',
        'hr_expense.menu_hr_product',
    ),
}


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.model
    @tools.ormcache('self.env.uid', 'frozenset(self.env.user.groups_id.ids)', 'debug')
    def _visible_menu_ids(self, debug=False):
        visible = super()._visible_menu_ids(debug)
        profils = self.env.user._beton_profils()
        if not profils:
            return visible
        roots = self.sudo().browse()
        for profil in profils:
            for xmlid in MENUS[profil]:
                roots |= self.sudo().env.ref(xmlid, raise_if_not_found=False) or roots
        allowed = set(self.sudo().with_context(**{'ir.ui.menu.full_list': True}).search(
            [('id', 'child_of', roots.ids)]).ids)
        for menu in roots:
            while menu:
                allowed.add(menu.id)
                menu = menu.parent_id
        return set(visible) & allowed
