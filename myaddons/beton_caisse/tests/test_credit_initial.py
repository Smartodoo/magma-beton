from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCreditInitial(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Caissier Test',
            'login': 'caissier_test_credit',
            'groups_id': [(6, 0, [
                cls.env.ref('base.group_user').id,
                cls.env.ref('base.group_partner_manager').id,
                cls.env.ref('beton_caisse.group_beton_caisse_caissier').id,
            ])],
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Service test', 'type': 'service', 'taxes_id': False,
            'supplier_taxes_id': False,
            'uom_id': cls.env.ref('uom.product_uom_unit').id,
            'uom_po_id': cls.env.ref('uom.product_uom_unit').id,
        })
        cls.cashbox = cls.env['beton.cashbox'].create({
            'name': 'Caisse test crédit', 'total_amount': 100000,
            'responsible_ids': [(6, 0, cls.user.ids)],
        })

    def _partner(self, kind='client', initial=0.0, **vals):
        return self.env['res.partner'].with_user(self.user).create({
            'name': 'Partenaire test', 'type_partenaire_beton': kind,
            'beton_credit_initial': initial, **vals,
        })

    def _sale(self, partner, amount):
        return self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id, 'product_uom_qty': 1,
                'price_unit': amount, 'tax_id': False,
            })],
        })

    def _purchase(self, partner, amount):
        return self.env['purchase.order'].create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id, 'product_qty': 1,
                'price_unit': amount, 'taxes_id': False,
            })],
        })

    def _versement(self, partner, amount):
        return self.env['beton.versement'].create({
            'partner_id': partner.id, 'cashbox_id': self.cashbox.id,
            'montant': amount,
        })

    def test_client_credit_adds_initial_sales_minus_payments(self):
        partner = self._partner('client', 1000)
        self.assertEqual(partner.beton_credit_client, 1000)
        self._sale(partner, 500).action_confirm()
        self.assertEqual(partner.beton_credit_client, 1500)
        self._versement(partner, 1200).action_confirm()
        self.assertEqual(partner.beton_credit_client, 300)
        self.assertEqual(partner.beton_credit_fournisseur, 0)

    def test_supplier_credit_adds_initial_purchases_minus_payments(self):
        partner = self._partner('fournisseur', 1000)
        self.assertEqual(partner.beton_credit_fournisseur, 1000)
        self._purchase(partner, 500).button_confirm()
        self.assertEqual(partner.beton_credit_fournisseur, 1500)
        self._versement(partner, 1200).action_confirm()
        self.assertEqual(partner.beton_credit_fournisseur, 300)
        self.assertEqual(partner.beton_credit_client, 0)

    def test_initial_credit_can_be_entered_later_on_existing_partner(self):
        partner = self._partner('client')
        partner.write({'beton_credit_initial': 700})
        self.assertEqual(partner.beton_credit_client, 700)

    def test_initial_credit_cannot_change_once_entered(self):
        partner = self._partner('client', 1000)
        for value in (2000, 0):
            with self.assertRaises(UserError):
                partner.write({'beton_credit_initial': value})
        self.assertEqual(partner.beton_credit_initial, 1000)

    def test_other_fields_stay_editable_when_locked(self):
        partner = self._partner('client', 1000)
        partner.write({'phone': '0555', 'beton_credit_initial': 1000})
        self.assertEqual(partner.phone, '0555')

    def test_form_locks_only_after_save(self):
        form = Form(self._partner('client'))
        form.beton_credit_initial = 100
        form.beton_credit_initial = 150  # correction avant enregistrement
        partner = form.save()
        self.assertEqual(partner.beton_credit_initial, 150)
        with self.assertRaises(AssertionError):
            Form(partner).beton_credit_initial = 200

    def test_initial_credit_not_duplicated(self):
        self.assertEqual(self._partner('client', 1000).copy().beton_credit_initial, 0)

    def test_initial_credit_counts_toward_limit(self):
        partner = self._partner('client', 1000, plafond_credit=1200)
        self.assertFalse(partner.beton_credit_over_limit)
        with self.assertRaises(UserError):
            self._sale(partner, 500).action_confirm()
        self.assertTrue(
            self._partner('client', 1300, plafond_credit=1200).beton_credit_over_limit)

    def test_versement_shows_partner_credit(self):
        for kind, confirm in (('client', lambda p: self._sale(p, 500).action_confirm()),
                              ('fournisseur', lambda p: self._purchase(p, 500).button_confirm())):
            with self.subTest(kind=kind):
                partner = self._partner(kind, 1000)
                confirm(partner)
                self._versement(partner, 200).action_confirm()
                versement = self._versement(partner, 50)
                self.assertEqual(versement.montant_total_partenaire, 1500)
                self.assertEqual(versement.montant_deja_verse, 200)
                self.assertEqual(versement.montant_credit, 1300)
