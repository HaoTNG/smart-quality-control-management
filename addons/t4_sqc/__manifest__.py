{
    'name': 'T4 QSC',
    'version': '19.0.1.7.0',
    'category': 'Quality',
    'summary': 'Quality Control Management',
    'description': """
T4 QSC - Quality Control Management
""",
    'author': 'T4TEK',
    'website': '',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'product',
        'mrp',
        'stock',
        'hr',
    ],
    'data': [
        'security/qsc_security.xml',
        'security/ir.model.access.csv',

        'data/sqc_defect_sequence.xml',
        'data/sqc_defect_severity_data.xml',
        'data/sqc_phase_sequence.xml',
        'data/sqc_system_param.xml',
        'data/stock_lot_patch_sequence.xml',
        'data/sqc_epc_data.xml',

        'views/qsc_severity_views.xml',
        'views/qsc_category_views.xml',
        'views/qsc_defect_views.xml',
        'views/qsc_document_views.xml',
        'views/qsc_plan_views.xml',
        'views/qsc_result_views.xml',
        'views/stock_lot_patch_views.xml',
        'views/sqc_epc_views.xml',
        'views/menu_views.xml',
        'views/qsc_kiosk_views.xml',
        'views/product_sku_views.xml',
        'views/kcs_kiosk_templates.xml',

        'report/qsc_report_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            't4_sqc/static/src/**/*',
        ],
        'web.assets_frontend': [
            't4_sqc/static/src/scss/kcs_kiosk.scss',
            't4_sqc/static/src/js/kcs_kiosk.js',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
}
