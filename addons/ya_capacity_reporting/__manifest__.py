{
    'name': 'YA Capacity Reporting',
    'version': '19.0.1.0.5',
    'category': 'Manufacturing',
    'summary': 'Read-only YA store, material and production output analysis',
    'depends': ['ya_workflow_navigation', 'ya_sale_production_capacity', 'ya_packing_store_delivery'],
    'data': ['security/ir.model.access.csv', 'security/report_rules.xml', 'views/store_receipt_report_views.xml', 'views/inventory_report_views.xml', 'views/production_report_views.xml'],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
