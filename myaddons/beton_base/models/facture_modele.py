import re

from odoo import fields, models
from odoo.tools import formatLang


class ResCompany(models.Model):
    _inherit = 'res.company'

    # En-tête du modèle de facture / facture proforma
    beton_facture_nom = fields.Char(string="Nom sur les factures")
    beton_facture_activite = fields.Char(string="Activité sur les factures")
    beton_facture_siege = fields.Text(string="Siège social sur les factures")
    beton_facture_mentions = fields.Boolean(
        string="Imprimer RC, NIF, NIS et AI de la société",
        help="Ajoute les numéros de l'onglet « Coordonnées Fiscales » en bas des factures.")

    def _beton_facture_siege(self):
        self.ensure_one()
        return self.beton_facture_siege or '\n'.join(
            filter(None, [self.street, self.street2, self.city]))

    def _beton_facture_mentions(self):
        self.ensure_one()
        if not self.beton_facture_mentions:
            return ''
        return '   '.join('%s : %s' % (label, value) for label, value in (
            ('RC', self.rc), ('NIF', self.nif), ('NIS', self.nis), ('AI', self.ai)) if value)

    def _beton_facture_preparer(self, doc, lignes, **valeurs):
        """Contenu commun à la facture et à la proforma.

        lignes : liste de (ligne, quantité, unité)."""
        self.ensure_one()
        currency = doc.currency_id
        reelles = [(ligne, qte, unite) for ligne, qte, unite in lignes if not ligne.display_type
                   or ligne.display_type == 'product']
        unites = {unite for _ligne, _qte, unite in reelles}
        commune = len(unites) == 1 and unites.pop()

        def nombre(value):
            return formatLang(self.with_context(lang='fr_FR').env, value, digits=2)

        contenu = []
        for ligne, qte, unite in lignes:
            if ligne.display_type in ('line_section', 'line_note'):
                contenu.append({'type': ligne.display_type, 'nom': ligne.name})
                continue
            pu = currency.round(ligne.price_subtotal / qte) if qte else ligne.price_unit
            nom = (ligne.name or ligne.product_id.name or '').strip()
            if ligne.discount:
                nom += '\nRemise %g %%' % ligne.discount
            contenu.append({
                'type': 'ligne', 'nom': nom, 'pu': pu, 'pu_texte': nombre(pu),
                'qte': nombre(qte) + ('' if commune else ' %s' % (unite.name or '')),
                'montant': nombre(ligne.price_subtotal)})
        if not contenu or contenu[0]['type'] != 'line_section':
            contenu.insert(0, {'type': 'line_section', 'nom': 'FOURNITURE'})

        lettres = currency.with_context(lang='fr_FR').amount_to_text(doc.amount_total)
        if abs(doc.amount_total) >= 2:
            lettres = re.sub(r'\bDinar\b', 'Dinars', lettres)
        client = doc.partner_id
        societe_client = client.commercial_partner_id
        return {
            'societe': self,
            'client': client.name or societe_client.name,
            'adresse': ' '.join(filter(None, [
                client.street, client.street2, client.zip, client.city])),
            'fiscal': [(label, client[champ] or societe_client[champ]) for label, champ in (
                ('RC', 'rc'), ('NIF', 'nif'), ('NIS', 'nis'), ('AI', 'ai'))],
            'unite': commune and (commune.name or '').upper(),
            'devise': currency.name,
            'lignes': contenu,
            'total_ht': nombre(doc.amount_untaxed),
            'total_tva': nombre(doc.amount_tax),
            'total_ttc': nombre(doc.amount_total),
            'lettres': lettres,
            **valeurs,
        }


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _get_name_invoice_report(self):
        self.ensure_one()
        if self.move_type in ('out_invoice', 'out_refund'):
            return 'beton_base.report_facture_document'
        return super()._get_name_invoice_report()

    def _beton_facture_valeurs(self):
        self.ensure_one()
        lignes = self.invoice_line_ids.sorted(lambda l: (l.sequence, l.id))
        ventes = self.sudo().invoice_line_ids.sale_line_ids.order_id
        chantiers = {v.chantier or v.production_beton_id.chantier for v in ventes}
        avoir = self.move_type == 'out_refund'
        return self.company_id._beton_facture_preparer(
            self, [(l, l.quantity, l.product_uom_id) for l in lignes],
            titre="Facture d'avoir" if avoir else 'Facture',
            document="facture d'avoir" if avoir else 'facture',
            numero='Brouillon' if self.state == 'draft' else self.name,
            date=self.invoice_date,
            chantier=', '.join(sorted(filter(None, chantiers))))


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _beton_facture_valeurs(self):
        self.ensure_one()
        return self.company_id._beton_facture_preparer(
            self, [(l, l.product_uom_qty, l.product_uom) for l in self.order_line],
            titre='Facture proforma', document='facture proforma',
            numero=self.name, date=self.date_order,
            chantier=self.chantier or self.sudo().production_beton_id.chantier)
