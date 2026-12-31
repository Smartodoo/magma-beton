import base64
import io
import re

from lxml import html
from PIL import Image

from odoo.tests import TransactionCase, new_test_user, tagged

RAPPORT = 'beton_base.report_bon_versement'


@tagged('post_install', '-at_install')
class TestBonVersement(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        unit = cls.env.ref('uom.product_uom_unit').id
        cls.taxe = cls.env['account.tax'].create({
            'name': 'TVA T', 'amount': 19, 'type_tax_use': 'sale'})

        def produit(name, kind):
            return cls.env['product.product'].create({
                'name': name, 'detailed_type': kind, 'uom_id': unit, 'uom_po_id': unit,
                'taxes_id': [(6, 0, cls.taxe.ids)], 'standard_price': 4321})
        cls.beton, cls.pompe = produit('Béton T350', 'product'), produit('Pompe T', 'service')
        cls.client = cls.env['res.partner'].create({'name': 'Client T'})

    def _vente(self, pompe=True, taxe=True, **vals):
        def ligne(product, qty, price):
            res = {'product_id': product.id, 'product_uom_qty': qty, 'price_unit': price}
            return (0, 0, res if taxe else {**res, 'tax_id': False})
        return self.env['sale.order'].create({
            'partner_id': self.client.id, 'date_order': '2026-12-30 10:00:00',
            'order_line': [ligne(self.beton, 8, 1000)] + ([ligne(self.pompe, 1, 3000)] if pompe else []),
            **vals})

    def _texte(self, order, user=None):
        report = self.env['ir.actions.report']
        content = (report.with_user(user) if user else report)._render_qweb_html(RAPPORT, order.ids)[0]
        return re.sub(r'\s+', ' ', html.fromstring(content).text_content())

    def test_contenu(self):
        programme = self.env['mrp.production'].create({
            'product_id': self.beton.id, 'product_qty': 8, 'objectif': 8,
            'chantier': 'Chantier T', 'date_coulage_prevue': '2027-01-05 09:00:00'})
        order = self._vente(production_beton_id=programme.id)
        texte = self._texte(order)
        for attendu in ('Bon de versement', order.name, '30/12/2026', 'Client T', 'Chantier T',
                        '05/01/2027', 'Béton T350', 'Location Pompe', 'Pompe T', 'Montant Total'):
            self.assertIn(attendu, texte)
        self.assertNotIn('4321', texte)  # jamais de coût interne
        vals = order._bon_versement_valeurs()
        self.assertEqual(vals['lignes'].product_id, self.beton)
        self.assertEqual(vals['montant_pompe'], 3000)
        self.assertEqual(8000 + vals['montant_pompe'] + order.amount_tax, order.amount_total)
        self.assertIn('TVA', texte)

    def test_sans_pompe_ni_programme_ni_taxe(self):
        order = self._vente(pompe=False, taxe=False, chantier='Direct T')
        texte = self._texte(order)
        self.assertIn('Direct T', texte)
        self.assertIn('Date du coulage', texte)
        self.assertNotIn('TVA', texte)
        self.assertFalse(order._bon_versement_valeurs()['montant_pompe'])

    def test_vendeur_sans_acces_aux_programmes(self):
        vendeur = new_test_user(self.env, 'vendeur_t', groups='sales_team.group_sale_salesman')
        programme = self.env['mrp.production'].create({
            'product_id': self.beton.id, 'product_qty': 8, 'objectif': 8, 'chantier': 'Chantier P'})
        order = self._vente(production_beton_id=programme.id, user_id=vendeur.id)
        self.assertIn('Chantier P', self._texte(order, vendeur))

    def test_dans_le_menu_imprimer(self):
        action = self.env.ref('beton_base.action_report_bon_versement')
        self.assertEqual(action.binding_model_id.model, 'sale.order')
        self.assertEqual((action.paperformat_id.format, action.paperformat_id.orientation),
                         ('A5', 'Landscape'))

    def test_filigrane_clair_ou_absent(self):
        order = self._vente()
        order.company_id.logo = False
        self.assertFalse(order._bon_versement_filigrane())
        self._texte(order)
        noir = io.BytesIO()
        Image.new('RGB', (900, 900), 'black').save(noir, 'PNG')
        order.company_id.logo = base64.b64encode(noir.getvalue())
        image = Image.open(io.BytesIO(base64.b64decode(order._bon_versement_filigrane())))
        self.assertGreater(image.getextrema()[0], 200)
