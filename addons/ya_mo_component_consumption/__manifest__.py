{
    'name': 'YA MO Component Consumption',
    'version': '19.0.1.0.0',
    'category': 'Manufacturing',
    'summary': 'Frozen planned recipe and actual-output packaging for YA Design B MOs',
    'depends': ['ya_sale_production_capacity', 'mrp_account', 'stock_no_negative'],
    'data': ['views/bom_consumption_views.xml'],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
