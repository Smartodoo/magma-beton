from unittest.mock import patch

from lxml import etree

from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPrixVente(TransactionCase):

    def _values(self):
        return {'name': 'Produit T', 'uom_id': self.env.ref('uom.product_uom_unit').id,
                'uom_po_id': self.env.ref('uom.product_uom_unit').id}

    def test_prix_de_vente_suit_la_case_peut_etre_vendu(self):
        for model, price in (('product.template', 'list_price'), ('product.product', 'lst_price')):
            with self.subTest(model=model):
                record = self.env[model].create({**self._values(), 'sale_ok': True})
                form = Form(record)
                form[price] = 120
                form.sale_ok = False
                with self.assertRaisesRegex(AssertionError, 'invisible'):
                    form[price] = 130
                form.sale_ok = True
                form[price] = 140
                form.save()
                self.assertEqual(record[price], 140)

    def test_libelle_masque_avec_le_champ(self):
        for model, price in (('product.template', 'list_price'), ('product.product', 'lst_price')):
            arch = etree.fromstring(self.env[model].get_view(view_type='form')['arch'])
            self.assertEqual(
                arch.xpath("//label[@for='%s']/@invisible" % price), ['not sale_ok'], model)

    def test_pas_de_rappel_a_la_creation(self):
        with patch.object(type(self.env['bus.bus']), '_sendone') as sendone:
            for sale_ok in (True, False):
                self.env['product.template'].create({**self._values(), 'sale_ok': sale_ok})
        rappels = [c for c in sendone.call_args_list if 'simple_notification' in c.args]
        self.assertFalse(rappels)
