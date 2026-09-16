{
    'name': 'SQC Kiosk',
    'version': '19.0.1.0.0',
    'category': 'Quality',
    'summary': 'Read-only KCS workspace for configured kiosk devices',
    'description': """
SQC Kiosk provides a read-only, touch-friendly KCS workspace. It reuses
screen_builder display sessions and field configuration while aggregating
KCS plan, document, checklist, defect, and result information.
    """,
    'author': 'T4TEK',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'web',
        't4_sqc',
        'screen_builder',
    ],
    'data': [
        'security/sqc_kiosk_security.xml',
        'security/ir.model.access.csv',
        'views/sqc_kiosk_device_views.xml',
        'views/sqc_kiosk_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            't4_sqc_kios/static/src/kiosk/kcs_kiosk_app.js',
            't4_sqc_kios/static/src/kiosk/kcs_kiosk_app.xml',
            't4_sqc_kios/static/src/kiosk/kcs_kiosk_app.scss',
        ],
    },
    'installable': True,
    'application': True,
}
