{
    'name': 'SQC Kiosk',
    'version': '19.0.1.3.0',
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
    ],
    'data': [
        'security/sqc_kiosk_security.xml',
        'security/ir.model.access.csv',
        'views/sqc_kiosk_device_views.xml',
        'views/sqc_kiosk_launcher_views.xml',
        'views/sqc_kiosk_templates.xml',
        'wizard/terminal_enrollment_wizard_views.xml',
    ],
    'assets': {
        'web.assets_frontend': [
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
