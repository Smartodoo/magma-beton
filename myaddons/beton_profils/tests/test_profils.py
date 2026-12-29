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
            }) for name in ('commerciale', 'acheteur', 'centraliste')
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
            'responsible_ids': [(6, 0, env.user.ids)]})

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

    # ---------------------------------------------------------- Centraliste

    def test_centraliste_lecture_seule(self):
        mo = self._mo(self.env['mrp.production'])
        as_cen = self.as_('centraliste', mo)
        self.assertEqual(as_cen.client_id.name, 'Client T')
        for call in (lambda: as_cen.write({'objectif': 9}), as_cen.action_confirm,
                     as_cen.unlink,
                     lambda: self.as_('centraliste', self.client).write({'phone': '1'}),
                     lambda: self.model('centraliste', 'res.partner').create({'name': 'x'}),
                     lambda: self.model('centraliste', 'beton.formule').create({}),
                     lambda: self.model('centraliste', 'beton.transport.ligne').create(
                         {'production_id': mo.id}),
                     lambda: self.model('centraliste', 'beton.objectif.wizard').create({})):
            with self.assertRaises(AccessError):
                call()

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
                ['beton_base.beton_menu_fabrication', 'beton_base.beton_menu_clients'],
                ['beton_base.beton_menu_fournisseurs', 'beton_base.beton_menu_ventes',
                 'beton_base.beton_menu_formules', 'contacts.menu_contacts',
                 'purchase.menu_purchase_root', 'stock.menu_stock_root']),
        }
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
        self.assertNotIn('action_ouvrir_annulation', self._buttons('centraliste', 'mrp.production'))
        self.assertNotIn('action_confirm', self._buttons('centraliste', 'mrp.production'))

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
