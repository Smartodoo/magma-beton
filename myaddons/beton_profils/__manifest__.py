{
    'name': 'Profils Centrale à Béton',
    'version': '17.0.1.11.2',
    'category': 'Administration',
    'summary': 'Profils Commerciale, Acheteur, Centraliste et Caissier avec accès limités',
    'license': 'LGPL-3',
    'depends': [
        'beton_base', 'beton_caisse', 'contacts', 'fleet', 'hr', 'hr_expense', 'mrp',
        'sale_management', 'sale_stock', 'purchase_stock',
    ],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'views/menus.xml',
        'views/caissier.xml',
        'views/res_users_views.xml',
    ],
    'installable': True,
}
