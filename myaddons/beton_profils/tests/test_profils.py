from lxml import etree

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged('post_install', '-at_install')
class TestProfils(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.users = {
            name: env['res.users'].with_context(no_reset_password=True).create({
                'name': name, 'login': 'test_profil_%s' % name,
                'email': '%s@example.com' % name, 'notification_type': 'inbox',
                'groups_id': [(6, 0, [env.ref('beton_profils.group_%s' % name).id])],
            }) for name in ('commerciale', 'acheteur', 'centraliste', 'caissier')
        }
        unit = env.ref('uom.product_uom_unit')
        common = {'uom_id': unit.id, 'uom_po_id': unit.id, 'taxes_id': False,
                  'supplier_taxes_id': False, 'standard_price': 10, 'list_price': 20}
        cls.matiere = env['product.product'].create({
            'name': 'Ciment test', 'detailed_type': 'product', **common})
        cls.beton = env['product.product'].create({
            'name': 'Béton test', 'detailed_type': 'product', **common})
        cls.stock_loc = env['stock.warehouse'].search([], limit=1).lot_stock_id
        for product in (cls.matiere, cls.beton):
            env['stock.quant']._update_available_quantity(product, cls.stock_loc, 1000)
        cls.bom = env['mrp.bom'].create({
            'product_tmpl_id': cls.beton.product_tmpl_id.id, 'product_qty': 1,
            'bom_line_ids': [(0, 0, {'product_id': cls.matiere.id, 'product_qty': 2})]})
        cls.client = env['res.partner'].create(
            {'name': 'Client T', 'type_partenaire_beton': 'client'})
        cls.fournisseur = env['res.partner'].create(
            {'name': 'Fournisseur T', 'type_partenaire_beton': 'fournisseur'})
        cls.cashbox = env['beton.cashbox'].create({
            'name': 'Caisse T', 'total_amount': 5000,
            'responsible_ids': [(6, 0, (env.user | cls.users['caissier']).ids)]})

    def as_(self, name, record):
        return record.with_user(self.users[name])

    def model(self, name, model):
        return self.env[model].with_user(self.users[name])

    def _po(self, env_model, qty=5):
        return env_model.create({
            'partner_id': self.fournisseur.id,
            'order_line': [(0, 0, {
                'product_id': self.matiere.id, 'product_qty': qty, 'price_unit': 10})]})

    def _so(self, env_model):
        return env_model.create({
            'partner_id': self.client.id,
            'order_line': [(0, 0, {
                'product_id': self.beton.id, 'product_uom_qty': 3, 'price_unit': 20})]})

    def _mo(self, env_model):
        form = Form(env_model)
        form.product_id = self.beton
        form.bom_id = self.bom
        form.product_qty = 4
        form.client_id = self.client
        form.objectif = 4
        return form.save()

    def _done(self, picking):
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.move_ids.picked = True
        res = picking.button_validate()
        self.assertEqual(picking.state, 'done', res)

    # ------------------------------------------------------------- Caissier

    def test_caissier_encaisse(self):
        order = self._so(self.env['sale.order'])
        order.action_confirm()
        entry = self.model('caissier', 'beton.caisse.entry').create({
            'cashbox_id': self.cashbox.id, 'client_id': self.client.id,
            'sale_order_id': order.id,
            'amount': 60, 'amount_paid': 60, 'description': 'Test'})
        entry.action_approve()
        self.assertEqual(entry.state, 'approuve')
        self.assertEqual(self.cashbox.total_amount, 5060)

    def test_caissier_versements_client_et_fournisseur(self):
        for partner, solde in ((self.client, 5010), (self.fournisseur, 5000)):
            versement = self.model('caissier', 'beton.versement').create({
                'partner_id': partner.id, 'cashbox_id': self.cashbox.id,
                'partner_type': partner.type_partenaire_beton, 'montant': 10})
            versement.action_confirm()
            self.assertEqual(versement.state, 'confirmed')
            self.assertEqual(self.cashbox.total_amount, solde)

    def test_caissier_choisit_un_bon(self):
        sale = self._so(self.env['sale.order'])
        sale.action_confirm()
        purchase = self._po(self.env['purchase.order'])
        purchase.button_confirm()
        for order in (sale, purchase):
            found = self.model('caissier', order._name).name_search(order.name)
            self.assertIn(order.id, [r[0] for r in found])
        with Form(self.model('caissier', 'beton.caisse.entry')) as form:
            form.cashbox_id = self.as_('caissier', self.cashbox)
            form.sale_order_id = self.as_('caissier', sale)
            form.description = 'Test'
        self.assertEqual(form.record.client_id, self.client)

    def test_caissier_imprime_un_recu(self):
        versement = self.model('caissier', 'beton.versement').create({
            'partner_id': self.client.id, 'cashbox_id': self.cashbox.id, 'montant': 10})
        versement.action_confirm()
        report = self.model('caissier', 'ir.actions.report')
        for name, record in (('beton_caisse.report_beton_versement_template', versement),
                             ('beton_caisse.report_beton_entry_template', versement.entry_id)):
            html = report._render_qweb_html(name, record.ids)[0]
            self.assertIn(record.name, html.decode())

    def test_caissier_contacts(self):
        partner = self.model('caissier', 'res.partner').create({'name': 'Nouveau client'})
        partner.phone = '0550 00 00 00'
        with self.assertRaises(AccessError):
            partner.unlink()

    def test_caissier_limites(self):
        order = self._so(self.env['sale.order'])
        purchase = self._po(self.env['purchase.order'])
        autre = self.env['beton.cashbox'].create({
            'name': 'Autre', 'responsible_ids': [(6, 0, self.env.user.ids)]})
        self.assertFalse(self.model('caissier', 'beton.cashbox').search([('id', '=', autre.id)]))
        for call in (lambda: self._so(self.model('caissier', 'sale.order')),
                     lambda: self._po(self.model('caissier', 'purchase.order')),
                     lambda: self.as_('caissier', order).write({'note': 'x'}),
                     lambda: self.as_('caissier', purchase).write({'notes': 'x'}),
                     lambda: self.as_('caissier', self.bom).write({'code': 'x'}),
                     lambda: self.model('caissier', 'beton.motif.annulation').create({}),
                     lambda: self.as_('caissier', self.cashbox).unlink()):
            with self.assertRaises(AccessError):
                call()

    # ---------------------------------------------------------- Commerciale

    def test_commerciale_vente_et_livraison(self):
        order = self._so(self.model('commerciale', 'sale.order'))
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
        self._done(order.picking_ids)

    def test_commerciale_cree_demande_mais_ne_valide_pas(self):
        order = self._po(self.model('commerciale', 'purchase.order'))
        order.order_line.product_qty = 6
        for call in (order.button_confirm, order.button_approve,
                     lambda: order.write({'state': 'purchase'}),
                     lambda: self.model('commerciale', 'purchase.order').create({
                         'partner_id': self.fournisseur.id, 'state': 'purchase'})):
            with self.assertRaises(UserError):
                call()
        self.assertEqual(order.state, 'draft')
        order.button_cancel()
        order.button_draft()

    def test_commerciale_ne_modifie_pas_une_demande_validee(self):
        order = self._po(self.env['purchase.order'])
        order.button_confirm()
        order = self.as_('commerciale', order)
        for call in (lambda: order.order_line.write({'product_qty': 50}),
                     lambda: order.order_line.write({'price_unit': 1}),
                     lambda: order.write({'partner_id': self.client.id}),
                     lambda: order.write({'order_line': [(0, 0, {
                         'product_id': self.beton.id, 'product_qty': 1})]}),
                     order.order_line.unlink, order.button_cancel, order.button_draft):
            with self.assertRaises(UserError):
                call()

    def test_commerciale_valide_reception(self):
        order = self._po(self.env['purchase.order'])
        order.button_confirm()
        self._done(self.as_('commerciale', order.picking_ids))
        self.assertEqual(order.order_line.qty_received, 5)

    def test_commerciale_reception_partielle_avec_reliquat(self):
        order = self._po(self.env['purchase.order'])
        order.button_confirm()
        picking = self.as_('commerciale', order.picking_ids)
        picking.move_ids.quantity = 2
        picking.move_ids.picked = True
        action = picking.button_validate()
        Form(self.model('commerciale', action['res_model']).with_context(
            action['context'])).save().process()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(len(order.picking_ids), 2)

    def test_commerciale_transfert_interne_et_reception_libre(self):
        warehouse = self.env['stock.warehouse'].search([], limit=1)
        supplier_loc = self.env.ref('stock.stock_location_suppliers')
        for ptype, src, dst in (
                (warehouse.in_type_id, supplier_loc, self.stock_loc),
                (warehouse.int_type_id, self.stock_loc, self.stock_loc)):
            picking = self.model('commerciale', 'stock.picking').create({
                'picking_type_id': ptype.id, 'location_id': src.id,
                'location_dest_id': dst.id,
                'move_ids': [(0, 0, {
                    'name': 'x', 'product_id': self.matiere.id, 'product_uom_qty': 9,
                    'location_id': src.id, 'location_dest_id': dst.id})]})
            picking.action_confirm()
            self._done(picking)

    def _quant(self):
        return self.env['stock.quant'].search([
            ('product_id', '=', self.matiere.id), ('location_id', '=', self.stock_loc.id)])

    def test_commerciale_ajuste_inventaire(self):
        quant = self._quant()
        as_com = self.as_('commerciale', quant).with_context(inventory_mode=True)
        as_com.write({'inventory_quantity': 800})
        as_com.action_apply_inventory()
        self.assertEqual(quant.quantity, 800)
        as_com.create({'product_id': self.beton.id, 'location_id': self.stock_loc.id,
                       'inventory_quantity': 50}).action_apply_inventory()
        self.assertEqual(self.beton.qty_available, 50)

    def test_commerciale_rebut_et_reapprovisionnement(self):
        scrap = self.model('commerciale', 'stock.scrap').create({
            'product_id': self.matiere.id, 'scrap_qty': 1})
        scrap.action_validate()
        self.assertEqual(scrap.state, 'done')
        self.model('commerciale', 'stock.warehouse.orderpoint').create({
            'product_id': self.matiere.id, 'product_min_qty': 5, 'product_max_qty': 10})

    def test_commerciale_configure_inventaire(self):
        self.model('commerciale', 'stock.location').create({
            'name': 'Silo test', 'location_id': self.stock_loc.id})

    def test_commerciale_cree_matiere_premiere(self):
        action = self.env.ref('beton_base.action_beton_matieres')
        form = Form(self.model('commerciale', 'product.template').with_context(
            **safe_eval(action.context)))
        form.name = 'Sable test'
        form.uom_id = self.env.ref('uom.product_uom_unit')
        self.assertEqual(form.save().classification_produit, 'matiere_premiere')

    def test_autres_profils_ne_modifient_pas_le_stock(self):
        for name in ('acheteur', 'centraliste'):
            quant = self.as_(name, self._quant()).with_context(inventory_mode=True)
            for call in (lambda: quant.write({'inventory_quantity': 1}),
                         quant.action_apply_inventory):
                with self.assertRaises(UserError):
                    call()
        self.assertEqual(self._quant().quantity, 1000)

    def test_commerciale_contacts(self):
        for kind in ('client', 'fournisseur'):
            partner = self.model('commerciale', 'res.partner').create(
                {'name': 'Nouveau', 'type_partenaire_beton': kind})
            partner.phone = '0555'
            with self.assertRaises(AccessError):
                partner.unlink()

    def test_commerciale_programme_complet(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        mo.action_confirm()
        mo.transport_ligne_ids = [(0, 0, {'quantite': 4})]
        mo.action_creer_confirmer_vente()
        with self.assertRaises(UserError):
            mo.button_mark_done()
        self.assertEqual(mo.state, 'confirmed')

    def test_commerciale_annule_programme(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        mo.action_confirm()
        self.model('commerciale', 'beton.annulation.wizard').create({
            'production_id': mo.id, 'motif': 'Pluie'}).action_confirmer_annulation()
        self.assertEqual(mo.state, 'cancel')

    def test_commerciale_choisit_camion_et_chauffeur(self):
        self.model('commerciale', 'fleet.vehicle').name_search('')
        self.model('commerciale', 'hr.employee').name_search(
            '', [('role_employe', '=', 'chauffeur')])

    def test_commerciale_caisse_lecture_seule(self):
        entry = self.env['beton.caisse.entry'].create({
            'cashbox_id': self.cashbox.id, 'client_id': self.client.id,
            'amount': 100, 'amount_paid': 100, 'description': 'Test'})
        as_com = self.as_('commerciale', entry)
        self.assertEqual(as_com.amount, 100)
        for call in (lambda: as_com.write({'amount': 1}), as_com.action_approve,
                     lambda: self.model('commerciale', 'beton.versement').create({
                         'partner_id': self.client.id, 'cashbox_id': self.cashbox.id,
                         'montant': 10}),
                     lambda: self.as_('commerciale', self.cashbox).write({'name': 'x'})):
            with self.assertRaises(UserError):
                call()

    def _payer(self, order, montant=None, **vals):
        """Ouvre l'assistant depuis le bon, comme à l'écran, puis enregistre."""
        action = order.action_register_beton_payment()
        form = Form(order.env[action['res_model']].with_context(**action['context']))
        form.cashbox_id = self.cashbox
        if montant is not None:
            form.montant = montant
        wizard = form.save()
        if vals:
            wizard.write(vals)
        return wizard.action_register_payment()

    def test_commerciale_encaisse_une_vente(self):
        order = self._so(self.model('commerciale', 'sale.order'))
        order.action_confirm()
        self._payer(order, 20)
        self.assertEqual(order.beton_payment_state, 'partial')
        self._payer(order)
        self.assertEqual(order.beton_payment_state, 'paid')
        self.assertEqual(self.cashbox.total_amount, 5060)
        self.assertEqual(order.beton_entry_ids.user_id, self.users['commerciale'])
        self.assertEqual(self.client.beton_credit_client, 0)

    def test_commerciale_paie_un_achat(self):
        order = self._po(self.env['purchase.order'])
        order.button_confirm()
        order = self.as_('commerciale', order)
        self._payer(order)
        self.assertEqual(order.beton_payment_state, 'paid')
        self.assertEqual(self.cashbox.total_amount, 4950)
        self.assertEqual(order.beton_expense_ids.user_id, self.users['commerciale'])

    def test_paiement_a_zero_accepte(self):
        vente = self._so(self.model('commerciale', 'sale.order'))
        vente.action_confirm()
        achat = self._po(self.env['purchase.order'])
        achat.button_confirm()
        self.cashbox.total_amount = 0
        for order, lignes in ((vente, 'beton_entry_ids'),
                              (self.as_('commerciale', achat), 'beton_expense_ids')):
            with self.subTest(order=order.name):
                self._payer(order, 0)
                self.assertEqual(order[lignes].mapped('amount_paid'), [0])
                self.assertEqual(order[lignes].state, 'approuve')
                self.assertEqual(order.beton_payment_state, 'not_paid')
                self.assertEqual(order.beton_amount_residual, order.amount_total)
                self.assertEqual(self.cashbox.total_amount, 0)
                with self.assertRaises(UserError):
                    self._payer(order, -5)
        self._payer(vente)  # le vrai paiement reste possible ensuite
        self.assertEqual(vente.beton_payment_state, 'paid')
        self.assertEqual(self.cashbox.total_amount, 60)

    def test_commerciale_paiements_refuses(self):
        brouillon = self._so(self.model('commerciale', 'sale.order'))
        with self.assertRaises(UserError):
            self._payer(brouillon)
        demande = self._po(self.model('commerciale', 'purchase.order'))
        with self.assertRaises(UserError):
            self._payer(demande)
        brouillon.action_confirm()
        with self.assertRaises(UserError):
            self._payer(brouillon, 61)
        # montants falsifiés dans la requête : le reste réel fait foi
        with self.assertRaises(UserError):
            self._payer(brouillon, 61, amount_total=1000)
        achat = self._po(self.env['purchase.order'])
        achat.button_confirm()
        self.cashbox.total_amount = 10
        with self.assertRaises(UserError):
            self._payer(self.as_('commerciale', achat).with_context(beton_force_approve=True))
        with self.assertRaises(UserError):
            self._payer(brouillon, 5, payment_type='expense_sheet')
        self.assertEqual(self.cashbox.total_amount, 10)

    def test_autres_profils_ne_paient_pas(self):
        for name in ('acheteur', 'centraliste'):
            with self.assertRaises(AccessError):
                self.model(name, 'beton.register.payment.wizard').create({})

    def test_bouton_paiement(self):
        for model in ('sale.order', 'purchase.order'):
            self.assertIn('action_register_beton_payment', self._buttons('commerciale', model))
        self.assertNotIn('action_register_beton_payment', self._buttons('acheteur', 'purchase.order'))
        self.assertNotIn('action_create_beton_versement', self._buttons('commerciale', 'res.partner'))

    # ------------------------------------------------------------- Acheteur

    def test_acheteur_corrige_et_valide(self):
        order = self._po(self.model('commerciale', 'purchase.order'))
        as_ach = self.as_('acheteur', order)
        as_ach.order_line.write({'price_unit': 8, 'product_qty': 7})
        as_ach.button_confirm()
        self.assertEqual(order.state, 'purchase')
        self.assertEqual(order.amount_untaxed, 56)
        self.assertTrue(order.picking_ids)

    def test_acheteur_valide_avec_reception_automatique(self):
        self.env.company.beton_auto_validate_receipts = True
        order = self._po(self.env['purchase.order'])
        self.as_('acheteur', order).button_confirm()
        self.assertEqual(order.picking_ids.state, 'done')

    def test_acheteur_refuse(self):
        order = self.as_('acheteur', self._po(self.env['purchase.order']))
        order.button_cancel()
        self.assertEqual(order.state, 'cancel')

    def test_acheteur_limites(self):
        with self.assertRaises(AccessError):
            self._po(self.model('acheteur', 'purchase.order'))
        order = self._po(self.env['purchase.order'])
        order.button_confirm()
        with self.assertRaises(UserError):
            self.as_('acheteur', order.picking_ids).button_validate()
        self._done(order.picking_ids)
        with self.assertRaises(AccessError):
            self.as_('acheteur', order).action_create_invoice()
        with self.assertRaises(AccessError):
            self.as_('acheteur', self.fournisseur).write({'phone': '1'})
        with self.assertRaises(AccessError):
            self.model('acheteur', 'sale.order').search([])
        with self.assertRaises(AccessError):
            self.model('acheteur', 'beton.caisse.entry').search([])

    def _limite_acheteur(self):
        autorise = self.env['res.partner'].create(
            {'name': 'Fournisseur autorisé', 'type_partenaire_beton': 'fournisseur', 'is_company': True})
        self.users['acheteur'].beton_fournisseur_valide_ids = autorise
        return autorise

    def test_acheteur_voit_et_valide_uniquement_ses_fournisseurs(self):
        autre = self.as_('acheteur', self._po(self.env['purchase.order']))
        ok = self.as_('acheteur', self._po(self.env['purchase.order']))
        ids = [autre.id, ok.id]
        achats, lignes = (self.model('acheteur', m) for m in ('purchase.order', 'purchase.order.line'))
        # Sans liste : tout est visible (la règle est relue dès que la liste change)
        self.assertEqual(achats.search_count([('id', 'in', ids)]), 2)
        autorise = self._limite_acheteur()
        ok.sudo().partner_id = autorise
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(achats.search([('id', 'in', ids)]), ok)
        self.assertEqual(lignes.search([('order_id', 'in', ids)]).order_id, ok)
        rapport = self.model('acheteur', 'purchase.report').search([('order_id', 'in', ids)])
        self.assertEqual(rapport.order_id, ok)
        self.assertTrue(ok.beton_peut_valider)
        for call in (lambda: autre.read(['name']), lambda: autre.order_line.read(['price_unit']),
                     lambda: autre.write({'notes': 'x'}), autre.button_confirm, autre.button_approve,
                     autre.button_cancel, (autre | ok).button_confirm,
                     lambda: autre.write({'state': 'purchase'}),
                     lambda: ok.write({'partner_id': self.fournisseur.id})):
            with self.assertRaises(UserError):
                call()
        self.assertEqual((autre.sudo().state, ok.state), ('draft', 'draft'))
        ok.order_line.write({'product_qty': 7})
        ok.button_confirm()
        self.assertEqual(ok.state, 'purchase')
        with self.assertRaises(UserError):
            ok.write({'partner_id': self.fournisseur.id})
        # Les autres comptes ne sont pas concernés ; l'administrateur valide le reste
        for name in ('commerciale', 'caissier'):
            self.assertEqual(self.model(name, 'purchase.order').search_count([('id', 'in', ids)]), 2)
        autre.with_user(self.env.ref('base.user_admin')).button_confirm()
        self.assertEqual(autre.sudo().state, 'purchase')
        self.users['acheteur'].beton_fournisseur_valide_ids = False
        self.assertEqual(achats.search_count([('id', 'in', ids)]), 2)

    def test_acheteur_valide_un_contact_du_fournisseur(self):
        contact = self.env['res.partner'].create(
            {'name': 'Dépôt', 'parent_id': self._limite_acheteur().id})
        order = self._po(self.env['purchase.order'])
        order.partner_id = contact
        self.assertTrue(self.model('acheteur', 'purchase.order').search([('id', '=', order.id)]))
        self.as_('acheteur', order).button_confirm()
        self.assertEqual(order.state, 'purchase')

    def test_acheteur_ne_change_pas_sa_limite(self):
        self._limite_acheteur()
        user = self.as_('acheteur', self.users['acheteur'])
        with self.assertRaises(AccessError):
            user.write({'beton_fournisseur_valide_ids': [(5,)]})

    def test_bouton_valider_masque_selon_fournisseur(self):
        arch = etree.fromstring(self.model('acheteur', 'purchase.order').get_view(view_type='form')['arch'])
        buttons = [b for b in arch.iter('button') if b.get('name') in ('button_confirm', 'button_approve')]
        self.assertEqual(len(buttons), 2)  # « Approuver » est réservé aux responsables
        for button in buttons:
            self.assertIn('not beton_peut_valider', button.get('invisible'))

    # ---------------------------------------------------------- Centraliste

    def _refuse(self, *calls):
        for call in calls:
            with self.assertRaises(UserError):
                call()

    def test_centraliste_limites(self):
        mo = self._mo(self.env['mrp.production'])
        as_cen = self.as_('centraliste', mo)
        self.assertEqual(as_cen.client_id.name, 'Client T')
        self._refuse(
            as_cen.action_creer_vente,
            lambda: self.as_('centraliste', self.bom).write({'product_qty': 2}),
            lambda: self.as_('centraliste', self.client).write({'phone': '1'}),
            lambda: self.model('centraliste', 'res.partner').create({'name': 'x'}),
            lambda: self.model('centraliste', 'beton.formule').create({}),
            lambda: self.model('centraliste', 'beton.objectif.wizard').create({}))
        self.assertEqual(mo.state, 'draft')

    def _modifie_programme(self, mo):
        camion = self.env['fleet.vehicle'].create({
            'model_id': self.env['fleet.vehicle.model'].create({
                'name': 'M', 'brand_id': self.env['fleet.vehicle.model.brand'].create(
                    {'name': 'B'}).id}).id})
        with Form(self.as_('centraliste', mo)) as form:
            form.objectif = 9
            form.chantier = 'Chantier modifié'
            form.date_start = '2027-01-15 08:00:00'
            with form.transport_ligne_ids.new() as line:
                line.vehicle_id = camion
                line.quantite = 4
        self.assertEqual((mo.objectif, mo.chantier), (9, 'Chantier modifié'))
        self.assertEqual(mo.transport_ligne_ids.vehicle_id, camion)
        self.assertEqual(mo.write_uid, self.users['centraliste'])

    def test_centraliste_modifie_brouillon(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        self._modifie_programme(mo)
        with Form(self.as_('centraliste', mo)) as form:
            form.product_qty = 6
        self.assertEqual(mo.product_qty, 6)
        self.assertEqual(mo.move_raw_ids.product_uom_qty, 12)

    def test_centraliste_modifie_confirme_puis_produit(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        mo.action_confirm()
        self._modifie_programme(mo)
        wizard = Form(self.model('centraliste', 'change.production.qty').with_context(
            active_model='mrp.production', active_id=mo.id))
        wizard.product_qty = 6
        wizard.save().change_prod_qty()
        self.assertEqual(mo.product_qty, 6)
        self.assertEqual(mo.move_raw_ids.product_uom_qty, 12)
        self.assertEqual(mo.state, 'confirmed')
        self.as_('centraliste', mo).button_mark_done()
        self.assertEqual(mo.qty_produced, 6)
        self.assertEqual(self.matiere.qty_available, 988)

    def test_centraliste_modifie_composants(self):
        unit = self.env.ref('uom.product_uom_unit')
        autre = self.env['product.product'].create({
            'name': 'Adjuvant test', 'detailed_type': 'product',
            'uom_id': unit.id, 'uom_po_id': unit.id})
        self.env['stock.quant']._update_available_quantity(autre, self.stock_loc, 100)
        for confirme in (False, True):
            with self.subTest(confirme=confirme):
                mo = self._mo(self.model('commerciale', 'mrp.production'))
                if confirme:
                    mo.action_confirm()
                as_cen = self.as_('centraliste', mo)
                with Form(as_cen) as form:
                    with form.move_raw_ids.new() as move:
                        move.product_id = autre
                        move.product_uom_qty = 3
                self.assertEqual(
                    mo.move_raw_ids.filtered(lambda m: m.product_id == autre).product_uom_qty, 3)
                if not confirme:
                    with Form(as_cen) as form:
                        form.move_raw_ids.remove(1)
                    self.assertEqual(mo.move_raw_ids.product_id, self.matiere)
                else:
                    move = as_cen.move_raw_ids.filtered(lambda m: m.product_id == autre)
                    with Form(as_cen) as form:
                        with form.move_raw_ids.edit(as_cen.move_raw_ids.ids.index(move.id)) as line:
                            line.quantity = 2
                    self.assertEqual(move.quantity, 2)

    def test_centraliste_programme_complet(self):
        """Du brouillon à la production, puis la commerciale vend."""
        mo = self._mo(self.model('centraliste', 'mrp.production'))
        self.assertEqual(mo.create_uid, self.users['centraliste'])
        mo.write({'transport_ligne_ids': [(0, 0, {'quantite': 4})]})
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(self.matiere.qty_available, 992)
        mo.write({'heure_fin': 10, 'chantier': 'Après production'})
        self.as_('commerciale', mo).action_creer_confirmer_vente()
        self.assertEqual(self.env['sale.order'].search(
            [('production_beton_id', '=', mo.id)]).state, 'sale')

    def test_centraliste_annule_remet_en_brouillon_supprime(self):
        # y compris un programme créé par la commerciale
        for auteur in ('centraliste', 'commerciale'):
            with self.subTest(auteur=auteur):
                mo = self.as_('centraliste', self._mo(self.model(auteur, 'mrp.production')))
                mo.action_confirm()
                action = mo.action_ouvrir_annulation()
                wizard = Form(self.model('centraliste', action['res_model']).with_context(
                    **action['context']))
                wizard.motif = 'Pluie'
                wizard.save().action_confirmer_annulation()
                self.assertEqual(mo.state, 'cancel')
                self.assertTrue(self.env['beton.motif.annulation'].search(
                    [('production_id', '=', mo.id)]))
                mo.action_reset_to_draft()
                self.assertEqual(mo.state, 'draft')
                mo.action_confirm()
                self.assertEqual(mo.state, 'confirmed')
                mo.action_cancel()
                copie = mo.copy()
                copie.unlink()
                self.assertFalse(copie.exists())

    def test_centraliste_annule_programme_avec_vente(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        mo.transport_ligne_ids = [(0, 0, {'quantite': 4})]
        mo.action_confirm()
        mo.action_creer_vente()
        vente = self.env['sale.order'].search([('production_beton_id', '=', mo.id)])
        action = self.model('centraliste', 'beton.annulation.wizard').create(
            {'production_id': mo.id, 'motif': 'Pluie'}).action_confirmer_annulation()
        self.assertEqual(action['type'], 'ir.actions.act_window_close')
        self.assertEqual((mo.state, vente.state), ('cancel', 'draft'))
        self.assertFalse(vente.order_line)
        motif = self.env['beton.motif.annulation'].search([('production_id', '=', mo.id)])
        self.assertEqual(motif.user_id, self.users['centraliste'])
        with self.assertRaises(AccessError):
            self.as_('centraliste', vente).read(['name'])

    def test_centraliste_plafond_credit_respecte(self):
        self.client.plafond_credit = 10
        mo = self._mo(self.model('centraliste', 'mrp.production'))
        with self.assertRaises(UserError):
            mo.action_confirm()
        self.assertEqual(mo.state, 'draft')

    def test_centraliste_ne_touche_pas_aux_autres_mouvements(self):
        achat = self._po(self.env['purchase.order'])
        achat.button_confirm()
        reception = achat.picking_ids.move_ids
        mo = self._mo(self.env['mrp.production'])
        mo.action_confirm()
        composant = self.as_('centraliste', mo.move_raw_ids)
        vals = {'name': 'x', 'product_id': self.matiere.id, 'product_uom_qty': 1,
                'location_id': self.stock_loc.id, 'location_dest_id': self.stock_loc.id}
        self._refuse(
            lambda: self.as_('centraliste', reception).write({'product_uom_qty': 1}),
            lambda: self.as_('centraliste', reception).unlink(),
            lambda: self.as_('centraliste', reception).write(
                {'raw_material_production_id': mo.id}),
            lambda: self.as_('centraliste', mo).write(
                {'move_raw_ids': [(1, reception.id, {'product_uom_qty': 1})]}),
            lambda: composant.write({'raw_material_production_id': False}),
            lambda: self.model('centraliste', 'stock.move').create(vals),
            lambda: self.model('centraliste', 'stock.move.line').create({
                'product_id': self.matiere.id, 'quantity': 1, 'location_id': self.stock_loc.id,
                'company_id': self.env.company.id, 'location_dest_id': self.stock_loc.id}))
        self.assertEqual(reception.product_uom_qty, 5)

    def test_centraliste_cree_bon_achat_seulement(self):
        form = Form(self.model('centraliste', 'purchase.order'))
        form.partner_id = self.fournisseur
        with form.order_line.new() as line:
            line.product_id = self.matiere
            line.product_qty = 5
        order = form.save()
        self.assertEqual(order.state, 'draft')
        self.assertEqual(order.amount_untaxed, 50)
        self.assertEqual(order.create_uid, self.users['centraliste'])
        self._refuse(
            order.button_confirm, order.button_approve, order.button_cancel, order.unlink,
            lambda: order.write({'notes': 'x'}),
            lambda: order.order_line.write({'product_qty': 1}),
            order.order_line.unlink,
            order.action_create_invoice,
            lambda: self.model('centraliste', 'purchase.order').create(
                {'partner_id': self.fournisseur.id, 'state': 'purchase'}))
        # L'acheteur reprend ensuite la demande
        self.as_('acheteur', order).button_confirm()
        self.assertEqual(order.state, 'purchase')

    def test_centraliste_ne_voit_pas_la_comptabilite(self):
        facture = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.client.id,
            'invoice_line_ids': [(0, 0, {'product_id': self.beton.id, 'price_unit': 20})]})
        lignes = self.model('centraliste', 'account.move.line')
        self.assertFalse(lignes.search([('move_id', '=', facture.id)]))
        self._refuse(lambda: self.as_('centraliste', facture).read(['name']),
                     lambda: self.as_('centraliste', facture.line_ids).write({'name': 'x'}))

    def test_centraliste_voit_seulement_ses_achats(self):
        sien = self._po(self.model('centraliste', 'purchase.order'))
        autre = self._po(self.model('commerciale', 'purchase.order'))
        # Une ligne ajoutée par l'acheteur sur son bon reste visible pour lui
        self.as_('acheteur', sien).write({'order_line': [(0, 0, {
            'product_id': self.beton.id, 'product_qty': 1, 'price_unit': 5})]})
        self.as_('acheteur', sien).button_confirm()
        ids = [sien.id, autre.id]
        achats, lignes = (self.model('centraliste', m) for m in ('purchase.order', 'purchase.order.line'))
        self.assertEqual(achats.search([('id', 'in', ids)]), sien)
        self.assertEqual(lignes.search([('order_id', 'in', ids)]).order_id, sien)
        self.assertEqual(len(self.as_('centraliste', sien).order_line), 2)
        self.assertEqual(self.as_('centraliste', sien).state, 'purchase')
        self._refuse(lambda: self.as_('centraliste', autre).read(['name']),
                     lambda: self.as_('centraliste', autre.order_line).read(['price_unit']))
        for name in ('commerciale', 'acheteur', 'caissier'):
            self.assertEqual(self.model(name, 'purchase.order').search_count([('id', 'in', ids)]), 2, name)

    def test_centraliste_aussi_acheteur_voit_tout(self):
        self.users['centraliste'].groups_id += self.env.ref('beton_profils.group_acheteur')
        autre = self._po(self.env['purchase.order'])
        self.assertEqual(self.as_('centraliste', autre).order_line.price_unit, 10)

    def test_centraliste_najoute_rien_a_un_bon_enregistre(self):
        order = self._po(self.model('centraliste', 'purchase.order'))
        self.env.flush_all()
        self.env.cr.execute("UPDATE purchase_order SET create_date = create_date - interval "
                            "'1 minute' WHERE id = %s", [order.id])
        order.invalidate_recordset()
        self._refuse(lambda: self.model('centraliste', 'purchase.order.line').create({
            'order_id': order.id, 'product_id': self.matiere.id,
            'product_qty': 1, 'price_unit': 10}))
        self.assertEqual(len(order.order_line), 1)

    def test_centraliste_produit_puis_commerciale_continue(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        mo.transport_ligne_ids = [(0, 0, {'quantite': 4})]
        mo.action_confirm()
        self.as_('centraliste', mo).button_mark_done()
        self.assertEqual(mo.state, 'done')
        self.assertEqual(mo.qty_produced, 4)
        self.assertEqual(self.beton.qty_available, 1004)
        self.assertEqual(self.matiere.qty_available, 992)
        self.assertEqual(mo.write_uid, self.users['centraliste'])
        mo.action_creer_confirmer_vente()
        order = self.env['sale.order'].search([('production_beton_id', '=', mo.id)])
        self.assertEqual(order.state, 'sale')
        self._done(self.as_('commerciale', order.picking_ids))
        self.assertEqual(self.beton.qty_available, 1000)

    def test_centraliste_ne_produit_pas_un_programme_non_confirme(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        with self.assertRaises(UserError):
            self.as_('centraliste', mo).button_mark_done()
        self.assertEqual(mo.state, 'draft')
        mo.action_confirm()
        mo.action_cancel()
        with self.assertRaises(UserError):
            self.as_('centraliste', mo).button_mark_done()
        self.assertEqual(mo.state, 'cancel')

    def test_centraliste_confirme_ecart_de_consommation(self):
        for method, consomme in (('action_confirm', 11), ('action_set_qty', 8)):
            with self.subTest(method=method):
                self.bom.consumption = 'warning'
                mo = self._mo(self.model('commerciale', 'mrp.production'))
                mo.action_confirm()
                mo.qty_producing = 4
                mo.move_raw_ids.quantity = 11
                mo.move_raw_ids.picked = True
                action = self.as_('centraliste', mo).button_mark_done()
                self.assertEqual(action['res_model'], 'mrp.consumption.warning')
                wizard = Form(self.model('centraliste', action['res_model']).with_context(
                    action['context'])).save()
                getattr(wizard, method)()
                self.assertEqual(mo.state, 'done')
                self.assertEqual(mo.move_raw_ids.quantity, consomme)

    def test_acheteur_ne_produit_pas(self):
        mo = self._mo(self.model('commerciale', 'mrp.production'))
        mo.action_confirm()
        with self.assertRaises(UserError):
            self.as_('acheteur', mo).button_mark_done()

    # ---------------------------------- Caissier : paiements et notes de frais

    def _employe(self, **vals):
        return self.env['hr.employee'].create({'name': 'Employé T', **vals})

    def _categorie(self):
        return self.env['product.product'].create({
            'name': 'Carburant T', 'detailed_type': 'service', 'can_be_expensed': True,
            'sale_ok': False, 'purchase_ok': False, 'standard_price': 0,
            'uom_id': self.env.ref('uom.product_uom_unit').id,
            'uom_po_id': self.env.ref('uom.product_uom_unit').id,
            'supplier_taxes_id': False})

    def _note(self, montant=300, employe=None, approuver=True):
        """Note saisie, soumise et approuvée par le caissier, comme à l'écran."""
        with Form(self.model('caissier', 'hr.expense'),
                  view='hr_expense.hr_expense_view_form') as form:
            form.name = 'Gasoil'
            form.employee_id = self.as_('caissier', employe or self._employe())
            form.product_id = self.as_('caissier', self._categorie())
            form.total_amount_currency = montant
        depense = form.record
        depense.action_submit_expenses()
        note = depense.sheet_id
        self.assertTrue(note)
        note.action_submit_sheet()
        if approuver:
            note.action_approve_expense_sheets()
            self.assertEqual(note.state, 'approve')
        return note

    def _payer_bouton(self, action, **vals):
        """Assistant ouvert par le bouton, avec les mêmes valeurs que le client web."""
        with Form(self.model('caissier', action['res_model']).with_context(
                **action['context'])) as form:
            form.cashbox_id = self.as_('caissier', vals.pop('cashbox_id', self.cashbox))
            for name, value in vals.items():
                form[name] = value
        form.record.action_register_payment()

    def test_caissier_paie_vente_et_achat_depuis_le_bon(self):
        sale = self._so(self.env['sale.order'])
        sale.action_confirm()
        purchase = self._po(self.env['purchase.order'])
        purchase.button_confirm()
        for order in (sale, purchase):
            self.assertIn('action_register_beton_payment', self._buttons('caissier', order._name))
            self._payer_bouton(self.as_('caissier', order).action_register_beton_payment(), montant=20)
            self.assertEqual(order.beton_amount_paid, 20)
        self.assertEqual(self.cashbox.total_amount, 5000)
        self.assertEqual(sale.beton_entry_ids.user_id, self.users['caissier'])
        self.assertFalse({'action_confirm', 'action_cancel'} & self._buttons('caissier', 'sale.order'))
        self.assertFalse({'button_confirm', 'button_cancel'} & self._buttons('caissier', 'purchase.order'))

    def test_caissier_ne_paie_pas_un_bon_non_confirme(self):
        for order in (self._so(self.env['sale.order']), self._po(self.env['purchase.order'])):
            with self.assertRaises(UserError):
                self._payer_bouton(self.as_('caissier', order).action_register_beton_payment(), montant=20)

    def test_caissier_menus_bons_confirmes(self):
        sale = self._so(self.env['sale.order'])
        purchase = self._po(self.env['purchase.order'])
        for order, xmlid in ((sale, 'beton_profils.action_ventes_caissier'),
                             (purchase, 'beton_profils.action_achats_caissier')):
            domain = safe_eval(self.env.ref(xmlid).domain)
            Model = self.model('caissier', order._name)
            self.assertNotIn(order.id, Model.search(domain).ids)
            getattr(order, 'action_confirm' if order == sale else 'button_confirm')()
            self.assertIn(order.id, Model.search(domain).ids)

    def test_caissier_note_de_frais_complete(self):
        # Employé sans e-mail professionnel : ne doit pas bloquer le paiement
        note = self._note(300, self._employe(work_email=False))
        self.assertIn('action_beton_payer_note', self._buttons('caissier', 'hr.expense.sheet'))
        self._payer_bouton(note.action_beton_payer_note(), montant=100)
        self.assertEqual(self.cashbox.total_amount, 4900)
        self.assertEqual(note.beton_payment_state, 'partial')
        self.assertEqual(note.sudo().account_move_ids.amount_residual, 200)
        self._payer_bouton(note.action_beton_payer_note())
        self.assertEqual(self.cashbox.total_amount, 4700)
        self.assertEqual(note.beton_payment_state, 'paid')
        self.assertEqual(note.state, 'done')
        self.assertIn(note.payment_state, ('paid', 'in_payment'))
        self.assertEqual(note.sudo().account_move_ids.amount_residual, 0)
        decaissements = note.sudo().beton_expense_ids
        self.assertEqual(sorted(decaissements.mapped('amount_paid')), [100, 200])
        self.assertEqual(set(decaissements.mapped('state')), {'approuve'})
        self.assertEqual(decaissements.cashbox_id, self.cashbox)
        self.assertEqual(decaissements.user_id, self.users['caissier'])
        self.assertEqual(decaissements.fournisseur, note.employee_id.sudo().work_contact_id)
        with self.assertRaises(UserError):
            self._payer_bouton(note.action_beton_payer_note(), montant=1)

    def test_caissier_note_par_cheque_caisse_banque(self):
        banque = self.env['beton.cashbox'].create({
            'name': 'Banque T', 'type': 'banque', 'total_amount': 1000,
            'responsible_ids': [(6, 0, self.users['caissier'].ids)]})
        note = self._note(300)
        self._payer_bouton(note.action_beton_payer_note(), cashbox_id=banque,
                    payment_method='cheque', bank_reference='CHQ-1')
        decaissement = note.sudo().beton_expense_ids
        self.assertEqual(decaissement.payment_method, 'cheque')
        self.assertEqual(decaissement.bank_reference, 'CHQ-1')
        self.assertEqual(decaissement.payment_id.journal_id.type, 'bank')
        self.assertEqual(banque.total_amount, 700)

    def test_caissier_note_refus(self):
        # Non approuvée
        note = self._note(300, approuver=False)
        with self.assertRaises(UserError):
            self._payer_bouton(note.action_beton_payer_note())
        note.action_approve_expense_sheets()
        # Montant nul ou trop élevé
        for montant in (0, 301):
            with self.assertRaises(UserError):
                self._payer_bouton(note.action_beton_payer_note(), montant=montant)
        # Caisse d'un autre responsable, même en appelant le serveur directement
        autre = self.env['beton.cashbox'].create({
            'name': 'Autre T', 'total_amount': 9000, 'responsible_ids': [(6, 0, self.env.user.ids)]})
        action = note.action_beton_payer_note()
        wizard = self.model('caissier', action['res_model']).with_context(
            **action['context']).create({'cashbox_id': autre.id, 'montant': 10})
        with self.assertRaises(AccessError):
            wizard.action_register_payment()
        # Solde insuffisant : rien n'est enregistré
        self.cashbox.total_amount = 50
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self._payer_bouton(note.action_beton_payer_note())
        self.assertEqual(self.cashbox.total_amount, 50)
        self.assertFalse(note.sudo().beton_expense_ids)

    def test_note_solde_insuffisant_bloque_aussi_admin(self):
        """Paiement standard d'Odoo : la caisse ne devient plus négative."""
        note = self._note(300).with_user(self.env.ref('base.user_admin'))
        note.employee_id.work_email = 'employe@example.com'
        note.action_sheet_move_create()
        self.cashbox.total_amount = 50
        action = note.action_register_payment()
        wizard = self.env['account.payment.register'].with_user(note.env.user).with_context(
            **action['context']).create({'beton_cashbox_id': self.cashbox.id})
        with self.assertRaises(UserError):
            wizard.action_create_payments()

    def test_caissier_decaissement_manuel_sur_note_refuse(self):
        note = self._note(300)
        with self.assertRaises(UserError):
            self.model('caissier', 'beton.caisse.expense').create({
                'cashbox_id': self.cashbox.id, 'expense_sheet_id': note.id,
                'amount': 300, 'amount_paid': 300, 'description': 'x'})

    def test_caissier_annule_un_paiement_de_note(self):
        note = self._note(300)
        self._payer_bouton(note.action_beton_payer_note())
        self.assertEqual(self.cashbox.total_amount, 4700)
        note.beton_expense_ids.action_to_draft()
        self.assertEqual(self.cashbox.total_amount, 5000)
        self.assertEqual(note.state, 'post')
        self.assertEqual(note.sudo().account_move_ids.amount_residual, 300)
        with self.assertRaises(UserError):
            note.beton_expense_ids.action_approve()
        self._payer_bouton(note.action_beton_payer_note())
        self.assertEqual(self.cashbox.total_amount, 4700)
        self.assertEqual(note.state, 'done')

    def test_admin_paie_ventes_achats_et_notes(self):
        """L'administrateur dispose des mêmes boutons et menus que le caissier."""
        admin = self.env.ref('base.user_admin')
        self.users['admin'] = admin
        self.addCleanup(self.users.pop, 'admin')
        self.cashbox.responsible_ids = [(4, admin.id)]
        note = self._note(300, self._employe(work_email=False)).with_user(admin)
        boutons = self._buttons('admin', 'hr.expense.sheet')
        self.assertIn('action_beton_payer_note', boutons)
        arch = etree.fromstring(self.model('admin', 'hr.expense.sheet').get_view(view_type='form')['arch'])
        for bouton in arch.iterfind('.//button[@name="action_register_payment"]'):
            self.assertEqual(bouton.get('invisible'), '1', 'un seul bouton de paiement')
        for model in ('sale.order', 'purchase.order'):
            self.assertIn('action_register_beton_payment', self._buttons('admin', model))
        visibles = self._menus('admin')
        for xmlid in ('beton_profils.menu_ventes_caissier', 'beton_profils.menu_achats_caissier'):
            self.assertIn(self.env.ref(xmlid), visibles)
        action = note.action_beton_payer_note()
        with Form(self.model('admin', action['res_model']).with_context(**action['context'])) as form:
            form.cashbox_id = self.as_('admin', self.cashbox)
        form.record.action_register_payment()
        self.assertEqual(self.cashbox.total_amount, 4700)
        self.assertEqual(note.state, 'done')
        self.assertEqual(note.account_move_ids.amount_residual, 0)
        self.assertEqual(note.beton_expense_ids.user_id, admin)

    def test_admin_non_responsable_de_la_caisse(self):
        """Un admin paie depuis toute caisse, même sans en être responsable."""
        admin = self.env.ref('base.user_admin').copy({
            'name': 'Admin T', 'login': 'test_profil_admin_t'})
        self.assertTrue(admin.has_group('beton_caisse.group_beton_caisse_comptable'))
        self.assertNotIn(admin, self.cashbox.responsible_ids)
        self.users['admin'] = admin
        self.addCleanup(self.users.pop, 'admin')
        sale = self._so(self.env['sale.order'])
        sale.action_confirm()
        purchase = self._po(self.env['purchase.order'])
        purchase.button_confirm()
        note = self._note(300)
        for record, action in ((sale, 'action_register_beton_payment'),
                               (purchase, 'action_register_beton_payment'),
                               (note, 'action_beton_payer_note')):
            with self.subTest(model=record._name):
                res = getattr(record.with_user(admin), action)()
                with Form(self.model('admin', res['res_model']).with_context(**res['context'])) as form:
                    form.cashbox_id = self.as_('admin', self.cashbox)
                form.record.action_register_payment()
                self.assertEqual(record.beton_payment_state, 'paid')
        # Il voit aussi les paiements saisis par les autres
        self.assertEqual(self.model('admin', 'beton.caisse.expense').search_count(
            [('cashbox_id', '=', self.cashbox.id)]), 2)

    def test_caissier_refuse_une_note(self):
        note = self._note(300, approuver=False)
        self.model('caissier', 'hr.expense.refuse.wizard').with_context(
            active_model='hr.expense.sheet', active_ids=note.ids).create(
            {'reason': 'Sans reçu', 'sheet_ids': [(6, 0, note.ids)]}).action_refuse()
        self.assertEqual(note.state, 'cancel')

    def test_caissier_categories_de_frais_seulement(self):
        with Form(self.model('caissier', 'product.product').with_context(
                default_can_be_expensed=1, default_detailed_type='service'),
                view='hr_expense.product_product_expense_form_view') as form:
            form.name = 'Repas T'
            form.uom_id = self.env.ref('uom.product_uom_unit')
        categorie = form.record
        self.assertEqual((categorie.can_be_expensed, categorie.sale_ok, categorie.purchase_ok),
                         (True, False, False))
        categorie.name = 'Repas'
        beton = self.as_('caissier', self.beton)
        for call in (lambda: beton.write({'list_price': 1}),
                     lambda: beton.product_tmpl_id.write({'list_price': 1}),
                     lambda: beton.write({'standard_price': 1}),
                     lambda: beton.product_tmpl_id.unlink(),
                     lambda: categorie.write({'sale_ok': True}),
                     lambda: beton.product_tmpl_id.write({
                         'can_be_expensed': True, 'sale_ok': False, 'purchase_ok': False})):
            with self.assertRaises(UserError):
                call()
        categorie.unlink()

    def test_caissier_pas_de_comptabilite(self):
        for model in ('account.move', 'account.payment', 'account.analytic.line'):
            self.assertFalse(self.model('caissier', model).check_access_rights('create', False), model)
        self.assertFalse({'action_sheet_move_create', 'action_register_payment'}
                         & self._buttons('caissier', 'hr.expense.sheet'))

    def test_autres_profils_ne_paient_pas_les_notes(self):
        note = self._note(300)
        wizard = self.model('commerciale', 'beton.register.payment.wizard').create({
            'cashbox_id': self.cashbox.id, 'montant': 10,
            'payment_type': 'expense_sheet', 'expense_sheet_id': note.id})
        with self.assertRaises(UserError):
            wizard.action_register_payment()

    # ---------------------------------------------------------------- Écrans

    def _menus(self, name):
        Menu = self.model(name, 'ir.ui.menu')
        return Menu.browse(Menu._visible_menu_ids()).sudo()

    def test_menus_visibles(self):
        ref = self.env.ref
        visible = {name: self._menus(name) for name in self.users}
        expected = {
            'commerciale': (
                ['sale.menu_sale_order', 'purchase.menu_purchase_rfq', 'stock.in_picking',
                 'stock.out_picking', 'beton_base.beton_menu_fabrication',
                 'beton_base.beton_menu_clients', 'beton_base.beton_menu_fournisseurs',
                 'beton_caisse.menu_beton_caisse_entry',
                 'beton_caisse.menu_beton_caisse_expense_purchase',
                 'beton_base.beton_menu_matieres',
                 'stock.menu_action_inventory_tree', 'stock.menu_stock_scrap',
                 'stock.menu_product_stock', 'stock.menu_action_warehouse_form'],
                ['beton_caisse.menu_beton_versement', 'beton_base.beton_menu_cout_revient',
                 'beton_base.beton_menu_dashboard']),
            'acheteur': (
                ['purchase.menu_purchase_rfq', 'purchase.menu_purchase_form_action'],
                ['beton_base.beton_menu_fabrication', 'sale.sale_menu_root',
                 'beton_caisse.menu_beton_caisse_root', 'beton_base.beton_menu_rapports']),
            'centraliste': (
                ['beton_base.beton_menu_fabrication', 'beton_base.beton_menu_clients',
                 'beton_base.beton_menu_achats'],
                ['beton_base.beton_menu_fournisseurs', 'beton_base.beton_menu_ventes',
                 'beton_base.beton_menu_formules', 'contacts.menu_contacts',
                 'purchase.menu_purchase_root', 'stock.menu_stock_root']),
        }
        expected['caissier'] = (
            ['beton_caisse.menu_beton_cashbox', 'beton_caisse.menu_beton_caisse_entry',
             'beton_caisse.menu_beton_caisse_expense_purchase', 'beton_caisse.menu_beton_versement',
             'contacts.res_partner_menu_contacts', 'beton_profils.menu_ventes_caissier',
             'beton_profils.menu_achats_caissier', 'beton_profils.menu_depenses_caissier',
             'beton_caisse.menu_beton_caisse_expense_note_frais',
             'hr_expense.menu_hr_expense_report', 'hr_expense.menu_hr_product'],
            ['beton_base.beton_menu_fabrication', 'beton_base.beton_menu_ventes',
             'hr_expense.menu_hr_expense_global_settings',
             'beton_base.beton_menu_dashboard', 'sale.sale_menu_root',
             'purchase.menu_purchase_root', 'stock.menu_stock_root'])
        for name, (shown, hidden) in expected.items():
            for xmlid in shown:
                self.assertIn(ref(xmlid), visible[name], '%s doit voir %s' % (name, xmlid))
            for xmlid in hidden:
                self.assertNotIn(ref(xmlid), visible[name], '%s ne doit pas voir %s' % (name, xmlid))
        admin = self.env.ref('base.user_admin')
        self.assertIn(ref('beton_base.beton_menu_dashboard').id,
                      self.env['ir.ui.menu'].with_user(admin)._visible_menu_ids())

    def _buttons(self, name, model):
        arch = self.model(name, model).get_view(view_type='form')['arch']
        return {b.get('name') for b in etree.fromstring(arch).iterfind('.//button')}

    def test_boutons_interdits_masques(self):
        self.assertNotIn('button_confirm', self._buttons('commerciale', 'purchase.order'))
        self.assertIn('button_confirm', self._buttons('acheteur', 'purchase.order'))
        self.assertNotIn('action_create_invoice', self._buttons('acheteur', 'purchase.order'))
        commerciale = self._buttons('commerciale', 'mrp.production')
        self.assertFalse({'button_mark_done', 'action_serial_mass_produce_wizard'} & commerciale)
        self.assertLessEqual({'action_confirm', 'action_creer_confirmer_vente'}, commerciale)
        self.assertIn('button_mark_done', self._buttons('centraliste', 'mrp.production'))
        self.assertNotIn('action_creer_vente', self._buttons('centraliste', 'mrp.production'))
        self.assertLessEqual({'action_confirm', 'action_ouvrir_annulation', 'action_reset_to_draft'},
                             self._buttons('centraliste', 'mrp.production'))
        self.assertFalse({'action_creer_confirmer_vente', 'button_scrap', 'button_unbuild'}
                         & self._buttons('centraliste', 'mrp.production'))
        self.assertIn(str(self.env.ref('mrp.action_change_production_qty').id),
                      self._buttons('centraliste', 'mrp.production'))
        self.assertFalse({'button_confirm', 'button_cancel', 'action_create_invoice',
                          'action_register_beton_payment'}
                         & self._buttons('centraliste', 'purchase.order'))

    def test_centraliste_ecrans_modifiables(self):
        def flags(model):
            arch = etree.fromstring(self.model('centraliste', model).get_view(view_type='form')['arch'])
            return [arch.get(k, '1').lower() in ('1', 'true') for k in ('create', 'edit', 'delete')]
        self.assertEqual(flags('mrp.production'), [True, True, True])
        self.assertEqual(flags('purchase.order'), [True, False, False])

    def _spec(self, model, node):
        """Même spécification de lecture que le client web."""
        spec = {}
        for field in node.iter('field'):
            parent = field.getparent()
            # <groupby> : champs du modèle regroupé, lus à part par le client web
            while parent is not node and parent.tag not in ('field', 'groupby'):
                parent = parent.getparent()
            if parent is not node:
                continue
            fname = field.get('name')
            ftype = self.env[model]._fields[fname]
            if ftype.type == 'many2one':
                spec[fname] = {'fields': {'display_name': {}}}
            elif ftype.type in ('one2many', 'many2many'):
                sub = {}
                for child in field:
                    if child.tag in ('tree', 'kanban', 'form'):
                        sub.update(self._spec(ftype.comodel_name, child))
                spec[fname] = {'fields': sub or {'display_name': {}}}
            else:
                spec[fname] = {}
        return spec

    def test_chaque_menu_souvre(self):
        """Ouvre liste et fiche de chaque menu visible, pour chaque profil."""
        so = self._so(self.env['sale.order'])
        so.action_confirm()
        self._po(self.env['purchase.order'])
        po = self._po(self.env['purchase.order'])
        po.button_confirm()
        # Bons déjà facturés : leurs écrans lisent aussi les factures
        so.order_line.qty_delivered = 3
        so._create_invoices()
        po.order_line.qty_received = 5
        po.action_create_invoice()
        self.assertTrue(so.invoice_ids and po.invoice_ids)
        self._note(300)
        mo = self._mo(self.env['mrp.production'])
        mo.transport_ligne_ids = [(0, 0, {'quantite': 4})]
        mo.action_confirm()
        for partner in (self.client, self.fournisseur):
            self.env['beton.versement'].create({
                'partner_id': partner.id, 'cashbox_id': self.cashbox.id,
                'montant': 10}).action_confirm()
        opened = {}
        for name, user in self.users.items():
            for menu in self._menus(name).filtered('action'):
                action = menu.action
                if action._name == 'ir.actions.server':
                    vals = self.env[action._name].with_user(user).browse(action.id).run()
                elif action._name == 'ir.actions.act_window':
                    vals = self.env['ir.actions.act_window'].with_user(user).browse(
                        action.id).sudo().read()[0]
                else:
                    continue
                if not vals or not vals.get('res_model'):
                    continue
                with self.subTest(profil=name, menu=menu.complete_name):
                    context = vals.get('context') or {}
                    if isinstance(context, str):
                        context = safe_eval(context, {
                            'uid': user.id, 'active_id': False, 'allowed_company_ids': self.env.company.ids})
                    Model = self.model(name, vals['res_model']).with_context(**context)
                    views = vals.get('views') or [(False, 'form')]
                    views = [v for v in views if v[1] != 'search'] + [(False, 'search')]
                    res = Model.get_views(views, {'toolbar': True})
                    record = Model.search([], limit=5)
                    for vtype in ('tree', 'kanban', 'form'):
                        if vtype in res['views'] and record:
                            spec = self._spec(vals['res_model'], etree.fromstring(
                                res['views'][vtype]['arch']))
                            record.web_read(spec)
                    if vals['res_model'] in ('mrp.production', 'res.partner', 'purchase.order',
                                             'sale.order', 'stock.picking') \
                            and Model.check_access_rights('create', False):
                        Form(Model)
                    opened.setdefault(name, []).append(menu.complete_name)
        for name, menus in opened.items():
            print('MENUS', name, len(menus), menus)
        self.assertEqual(set(opened), set(self.users))

    def test_administrateur_produit(self):
        mo = self._mo(self.env['mrp.production'].with_user(self.env.ref('base.user_admin')))
        mo.action_confirm()
        mo.button_mark_done()
        self.assertEqual(mo.state, 'done')

    def test_administrateur_non_limite(self):
        admin = self.env.ref('base.user_admin')
        order = self._po(self.env['purchase.order'].with_user(admin))
        order.button_confirm()
        self.assertEqual(order.state, 'purchase')
