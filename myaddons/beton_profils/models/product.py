from odoo import api, models
from odoo.exceptions import UserError

MSG_PRODUIT = "Votre profil permet de gérer uniquement les catégories de notes de frais."
CATEGORIE = {'can_be_expensed': True, 'sale_ok': False, 'purchase_ok': False,
             'detailed_type': 'service'}


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _beton_caissier_seul(self):
        return not self.env.su and self.env.user._beton_profils() == ('caissier',)

    def _beton_check_categorie_frais(self):
        """Le groupe « Notes de frais » ouvre tous les produits en écriture : le
        caissier est limité aux catégories de frais, ni vendues ni achetées."""
        if self._beton_caissier_seul() and any(
                product[name] != value for product in self.sudo()
                for name, value in CATEGORIE.items()):
            raise UserError(MSG_PRODUIT)

    @api.model_create_multi
    def create(self, vals_list):
        if self._beton_caissier_seul():
            vals_list = [{**vals, **CATEGORIE} for vals in vals_list]
        return super().create(vals_list)

    def write(self, vals):
        self._beton_check_categorie_frais()
        res = super().write(vals)
        self._beton_check_categorie_frais()
        return res

    def unlink(self):
        self._beton_check_categorie_frais()
        return super().unlink()


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model_create_multi
    def create(self, vals_list):
        if self.product_tmpl_id._beton_caissier_seul():
            vals_list = [{**vals, **CATEGORIE} if not vals.get('product_tmpl_id') else vals
                         for vals in vals_list]
        products = super().create(vals_list)
        products.product_tmpl_id._beton_check_categorie_frais()
        return products

    def write(self, vals):
        self.product_tmpl_id._beton_check_categorie_frais()
        res = super().write(vals)
        self.product_tmpl_id._beton_check_categorie_frais()
        return res

    def unlink(self):
        self.product_tmpl_id._beton_check_categorie_frais()
        return super().unlink()
