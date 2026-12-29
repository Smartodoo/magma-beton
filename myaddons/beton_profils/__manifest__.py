{
    'name': 'Profils Centrale à Béton',
    'version': '17.0.1.1.0',
    'category': 'Administration',
    'summary': 'Profils Commerciale, Acheteur et Centraliste avec accès limités',
    'license': 'LGPL-3',
    'depends': [
        'beton_base', 'beton_caisse', 'contacts', 'fleet', 'hr', 'mrp',
        'sale_management', 'sale_stock', 'purchase_stock',
    ],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'views/menus.xml',
    ],
    'installable': True,
}
