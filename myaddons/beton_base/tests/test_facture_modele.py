import re

from lxml import html

from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestFactureModele(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.m3 = env.ref('uom.product_uom_cubic_meter')
        cls.jour = env.ref('uom.product_uom_day')
        cls.taxe = env['account.tax'].create({'name': 'TVA T', 'amount': 19, 'type_tax_use': 'sale'})

        def produit(name, kind, uom):
            return env['product.product'].create({
                'name': name, 'detailed_type': kind, 'uom_id': uom.id, 'uom_po_id': uom.id,
                'invoice_policy': 'order', 'taxes_id': [(6, 0, cls.taxe.ids)], 'standard_price': 4321})
        cls.beton = produit('Béton T350', 'product', cls.m3)
        cls.pompe = produit('Pompe T', 'service', cls.jour)
        cls.client = env['res.partner'].create({
            'name': 'Client T', 'street': 'Rue T', 'city': 'Alger',
            'rc': 'RC-T', 'nif': 'NIF-T', 'nis': 'NIS-T', 'ai': 'AI-T'})
        env.company.write({
            'beton_facture_nom': 'EURL T', 'beton_facture_activite': 'Activité T',
            'beton_facture_siege': 'Siège T', 'beton_facture_mentions': False})

    def _vente(self, *lignes):
        return self.env['sale.order'].create({
            'partner_id': self.client.id, 'chantier': 'Chantier T', 'date_order': '2026-07-23 10:00:00',
            'order_line': [(0, 0, {'product_id': p.id, 'product_uom_qty': q, 'price_unit': u})
                           for p, q, u in lignes or [(self.pompe, 1, 180000)]]})

    def _facture(self, order):
        order.action_confirm()
        move = order._create_invoices()
        move.invoice_date = '2026-07-23'
        return move

    def _texte(self, report, record):
        content = self.env['ir.actions.report']._render_qweb_html(report, record.ids)[0]
        self.root = html.fromstring(content)
        return re.sub(r'\s+', ' ', self.root.text_content())

    def _verifie(self, texte, *attendus):
        for attendu in attendus:
            self.assertIn(attendu, texte)
        self.assertNotIn('4321', texte)

    COMMUN = ('EURL T', 'Activité T', 'Siège T', 'Date : 23/07/2026', 'Désignation du client', 'Client T',
              'Rue T', 'RC-T', 'NIF-T', 'NIS-T', 'AI-T', 'FOURNITURE', 'Pompe T', '(Chantier T)',
              'TOTAL HT', 'TOTAL TVA', 'TOTAL TTC', 'Le Gérant',
              'Deux Cent Quatorze Mille Deux Cents Dinars')

    def test_facture(self):
        move = self._facture(self._vente())
        self.assertIn('Brouillon', self._texte('account.report_invoice', move))
        move.action_post()
        for report in ('account.report_invoice', 'account.report_invoice_with_payments'):
            with self.subTest(report=report):
                texte = self._texte(report, move)
                self._verifie(texte, 'N° ' + move.name, 'Arrêtée la présente facture à la somme de', *self.COMMUN)
                self.assertNotIn('proforma', texte)
                self.assertEqual(self.root.get('data-report-margin-top'), '5')
                self.assertEqual(self.root.xpath("//div[contains(@class,'article')]/@data-oe-id"), [str(move.id)])

    def test_proforma(self):
        order = self._vente()
        texte = self._texte('sale.report_saleorder_pro_forma', order)
        self._verifie(texte, 'Facture proforma', 'N° ' + order.name,
                      'Arrêtée la présente facture proforma à la somme de', *self.COMMUN)

    def test_proforma_dans_le_menu_de_tous_les_vendeurs(self):
        vendeur = new_test_user(self.env, 'vendeur_f', groups='sales_team.group_sale_salesman')
        actions = self.env['ir.actions.actions'].with_user(vendeur).get_bindings('sale.order')['report']
        self.assertIn(self.env.ref('sale.action_report_pro_forma_invoice').id, [a['id'] for a in actions])

    def test_unites(self):
        """Unité dans le titre de colonne si elle est commune, sinon sur chaque ligne."""
        order = self._vente((self.beton, 24, 9500))
        self.assertIn('(%s)' % self.m3.name.upper(), self._texte('sale.report_saleorder_pro_forma', order))
        order = self._vente((self.beton, 24, 9500), (self.pompe, 1, 30000))
        texte = self._texte('sale.report_saleorder_pro_forma', order)
        self.assertNotIn('(%s)' % self.m3.name.upper(), texte)
        self._verifie(texte, '24,00 ' + self.m3.name, '1,00 ' + self.jour.name)

    def test_avoir_et_remise(self):
        order = self._vente((self.pompe, 1, 1000))
        order.order_line.discount = 10
        move = self._facture(order)
        move.action_post()
        self._verifie(self._texte('account.report_invoice', move), 'Remise 10')
        self.assertEqual(move._beton_facture_valeurs()['lignes'][1]['pu'], 900)
        self._verifie(self._texte('account.report_invoice', move._reverse_moves()), "Facture d'avoir")

    def test_facture_fournisseur_inchangee(self):
        move = self.env['account.move'].create({'move_type': 'in_invoice', 'partner_id': self.client.id})
        self.assertEqual(move._get_name_invoice_report(), 'account.report_invoice_document')
        self._texte('account.report_invoice', move)
        self.assertIsNone(self.root.get('data-report-margin-top'))

    def test_mentions_fiscales_de_la_societe_en_option(self):
        self.env.company.rc = 'RC-SOCIETE'
        order = self._vente()
        self.assertNotIn('RC-SOCIETE', self._texte('sale.report_saleorder_pro_forma', order))
        self.env.company.beton_facture_mentions = True
        self.assertIn('RC-SOCIETE', self._texte('sale.report_saleorder_pro_forma', order))
