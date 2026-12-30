from lxml import html

from odoo.tests import Form, TransactionCase, tagged

VALEURS = {
    'rc': '15/00-0012345B26',
    'nif': '000015012345678',
    'nis': '000015098765432',
    'ai': '15123456789',
}
LAYOUTS = ('boxed', 'standard', 'striped', 'bold')


@tagged('post_install', '-at_install')
class TestCoordonneesFiscales(TransactionCase):

    def setUp(self):
        super().setUp()
        self.env.company.report_footer = False

    def _pied_de_page(self, layout):
        """Texte du pied de page d'un devis imprimé avec cette mise en page."""
        self.env.company.external_report_layout_id = self.env.ref(
            'web.external_layout_%s' % layout)
        order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Client T'}).id})
        content = self.env['ir.actions.report']._render_qweb_html(
            'sale.report_saleorder', order.ids)[0]
        footers = html.fromstring(content).xpath(
            "//div[contains(concat(' ', @class, ' '), ' footer ')]")
        self.assertTrue(footers, layout)
        return ' '.join(footers[0].text_content().split())

    def test_saisie_sur_la_fiche_societe_partagee_avec_le_contact(self):
        company = self.env.company
        with Form(company, view='base.view_company_form') as form:
            for name, value in VALEURS.items():
                form[name] = value
        for name, value in VALEURS.items():
            self.assertEqual(company.partner_id[name], value)

    def test_numeros_imprimes_dans_toutes_les_mises_en_page(self):
        self.env.company.partner_id.write(VALEURS)
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                footer = self._pied_de_page(layout)
                for name, value in VALEURS.items():
                    self.assertIn('%s : %s' % (name.upper(), value), footer)

    def test_numero_vide_non_imprime(self):
        self.env.company.partner_id.write({**VALEURS, 'ai': False})
        footer = self._pied_de_page('boxed')
        self.assertIn('NIS : %s' % VALEURS['nis'], footer)
        self.assertNotIn('AI :', footer)

    def test_numero_deja_dans_le_pied_de_page_non_repete(self):
        self.env.company.partner_id.write(VALEURS)
        self.env.company.report_footer = '<p>R.C.N° 15/00-0012345b26 N.I.F : 000 015 012 345 678</p>'
        footer = self._pied_de_page('boxed')
        self.assertNotIn('RC :', footer)
        self.assertNotIn('NIF :', footer)
        self.assertIn('NIS : %s' % VALEURS['nis'], footer)
