{
    'name': 'SQC Kiosk',
    'version': '19.0.1.8.0',
    'category': 'Quality',
    'summary': 'Hardcoded KCS kiosk interface for SQC inspection workflow',
    'description': """
SQC Kiosk provides a dedicated hardcoded KCS terminal interface.
It does not depend on Screen Builder. The UI is implemented directly with
Odoo HTTP/QWeb, JavaScript and SCSS while KCS data remains dynamic.
    """,
    'author': 'T4TEK',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'web',
        'website',
        't4_sqc',
        'hr',
        'stock',
        'mrp',
    ],
    'data': [
        'security/sqc_kiosk_security.xml',
        'security/ir.model.access.csv',
        'data/sqc_kiosk_device_category_data.xml',
        'data/sqc_kiosk_sequence_data.xml',
        'data/sqc_kiosk_session_data.xml',
        'data/sqc_kiosk_enrollment_cleanup_data.xml',
        'views/sqc_kiosk_device_views.xml',
        'views/sqc_kiosk_device_category_views.xml',
        'views/sqc_kiosk_enrollment_views.xml',
        'views/sqc_kiosk_launcher_views.xml',
        'views/sqc_kiosk_templates.xml',
        'views/sqc_kiosk_device_log_views.xml',
        'views/sqc_kiosk_repair_request_views.xml',
        'wizard/terminal_enrollment_wizard_views.xml',
        'wizard/sqc_kiosk_device_retire_wizard_views.xml',
        'views/sqc_kiosk_menus.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            't4_sqc_kios/static/src/kiosk/kiosk_api_client.js',
            't4_sqc_kios/static/src/kiosk/kcs_kiosk_app.js',
            't4_sqc_kios/static/src/kiosk/kcs_kiosk_app.xml',
            't4_sqc_kios/static/src/kiosk/kcs_kiosk_app.scss',
            't4_sqc_kios/static/src/kiosk/terminal_connect.js',
        ],
        'web.assets_backend': [
            't4_sqc_kios/static/src/launcher/kiosk_launcher.js',
            't4_sqc_kios/static/src/launcher/kiosk_launcher.xml',
            't4_sqc_kios/static/src/launcher/kiosk_launcher.scss',
        ],
    },
    'installable': True,
    'application': True,
}
