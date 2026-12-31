from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestTransport(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.modele = env['fleet.vehicle.model'].create({
            'name': 'Malaxeur', 'brand_id': env['fleet.vehicle.model.brand'].create({'name': 'T'}).id})
        cls.chauffeur = env['hr.employee'].create({'name': 'Ali T', 'role_employe': 'chauffeur'})
        cls.camion = cls._camion(driver_id=cls.chauffeur.work_contact_id.id, capacite_m3=7)
        unit = env.ref('uom.product_uom_unit')
        beton = env['product.product'].create({
            'name': 'Béton T', 'detailed_type': 'product', 'uom_id': unit.id, 'uom_po_id': unit.id})
        cls.programme = env['mrp.production'].create({
            'product_id': beton.id, 'product_qty': 30, 'objectif': 30})

    @classmethod
    def _camion(cls, **vals):
        return cls.env['fleet.vehicle'].create({'model_id': cls.modele.id, **vals})

    def test_chauffeur_rempli_avec_celui_du_camion(self):
        autre = self.env['hr.employee'].create({'name': 'Omar T', 'role_employe': 'chauffeur'})
        camion2 = self._camion(driver_id=autre.work_contact_id.id)
        with Form(self.programme) as form:
            with form.transport_ligne_ids.new() as ligne:
                ligne.vehicle_id = self.camion
                self.assertEqual(ligne.chauffeur_id, self.chauffeur)
                ligne.vehicle_id = camion2
                self.assertEqual(ligne.chauffeur_id, autre)
                # remplacement ponctuel toujours possible
                ligne.chauffeur_id = self.chauffeur
                ligne.vehicle_id = self._camion()
                self.assertFalse(ligne.chauffeur_id)
                ligne.vehicle_id = camion2
                ligne.chauffeur_id = self.chauffeur
        self.assertEqual(self.programme.transport_ligne_ids.chauffeur_id, self.chauffeur)

    def test_conducteur_sans_fiche_employe(self):
        """Un conducteur saisi comme simple contact obtient sa fiche chauffeur."""
        contact = self.env['res.partner'].create({'name': 'Momo T'})
        camion = self._camion(driver_id=contact.id)
        employe = self.env['hr.employee'].search([('work_contact_id', '=', contact.id)])
        self.assertEqual((employe.name, employe.role_employe), ('Momo T', 'chauffeur'))
        self.assertTrue(contact.is_chauffeur)
        self.assertEqual(camion.driver_id, contact)
        camion2 = self._camion()
        camion2.driver_id = contact
        self.assertEqual(self.env['hr.employee'].search_count([('work_contact_id', '=', contact.id)]), 1)
        with Form(self.programme) as form:
            with form.transport_ligne_ids.new() as ligne:
                ligne.vehicle_id = camion2
                self.assertEqual(ligne.chauffeur_id, employe)

    def test_quantite_limitee_a_la_capacite(self):
        def lignes(*quantites, camion=self.camion):
            self.programme.write({'transport_ligne_ids': [(5,)] + [
                (0, 0, {'vehicle_id': camion.id, 'quantite': q}) for q in quantites]})
        lignes(7, 6.5)  # deux voyages du même camion
        for quantites in ((7.5,), (7, 8)):
            with self.assertRaisesRegex(ValidationError, '7'):
                lignes(*quantites)
        ligne = self.programme.transport_ligne_ids[:1]
        with self.assertRaises(ValidationError):
            ligne.quantite = 9
        lignes(50, camion=self._camion())  # capacité non renseignée : pas de limite
        with self.assertRaises(ValidationError):
            self.programme.transport_ligne_ids.vehicle_id = self.camion

    def test_avertissement_a_la_saisie(self):
        ligne = self.env['beton.transport.ligne'].new({'vehicle_id': self.camion.id, 'quantite': 8})
        self.assertIn('7', ligne._onchange_capacite_camion()['warning']['message'])
        ligne.quantite = 7
        self.assertFalse(ligne._onchange_capacite_camion())
