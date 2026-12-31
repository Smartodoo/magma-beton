from lxml import html

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestRapportVente(TransactionCase):

    def test_devis_et_commande_sans_cout_interne(self):
        unit = self.env.ref('uom.product_uom_unit')
        product = self.env['product.product'].create({
            'name': 'Beton T', 'uom_id': unit.id, 'uom_po_id': unit.id,
            'standard_price': 1234.56, 'taxes_id': False})
        order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Client T'}).id,
            'order_line': [(0, 0, {
                'product_id': product.id, 'product_uom_qty': 1, 'price_unit': 9000})]})
        for state in ('draft', 'sale'):
            if state == 'sale':
                order.action_confirm()
            for report in ('sale.report_saleorder', 'sale.report_saleorder_raw',
                           'sale.report_saleorder_pro_forma'):
                with self.subTest(state=state, report=report):
                    content = self.env['ir.actions.report']._render_qweb_html(report, order.ids)[0]
                    text = html.fromstring(content).text_content()
                    self.assertNotIn('Coût', text)
                    self.assertNotIn('1234.56', text)
                    self.assertEqual(text.count('Beton T'), 1)
                    if report == 'sale.report_saleorder_pro_forma':
                        # Modèle de facture du client (voir test_facture_modele)
                        self.assertIn('Arrêtée la présente facture proforma', text)
                    else:
                        self.assertIn('Chantier', text)
                        self.assertIn('Arrêté le montant', text)
