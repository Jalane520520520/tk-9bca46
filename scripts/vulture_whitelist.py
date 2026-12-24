"""Names vulture reports in spm_report that are used where it cannot see.

Vulture runs at its default, min confidence 0 (ticket 58): pyproject.toml
[tool.vulture] lists this file beside spm_report. Each line is one name with
the reason it is kept. A name that is really unused is removed from the code,
not added here.
"""

from vulture.whitelist_utils import Whitelist

_ = Whitelist()

# python-docx: properties the Word renderers set; python-docx writes them into
# the .docx, nothing in our code reads them back.
_.alignment  # paragraph and table alignment
_.bottom_margin  # page margins of the section
_.footer_distance  # section footer distance
_.header_distance  # section header distance
_.is_linked_to_previous  # the header of a section
_.left_margin  # page margins of the section
_.line_spacing  # paragraph format
_.page_break_before  # paragraph format
_.page_height  # page size of the section
_.page_width  # page size of the section
_.rgb  # font colour
_.right_margin  # page margins of the section
_.space_after  # paragraph format
_.space_before  # paragraph format
_.top_margin  # page margins of the section
_.vertical_alignment  # table cell

# The standard library calls these on our subclasses.
_.optionxform  # configparser keeps settings.ini keys as written (config.py)
_.log_message  # http.server request log, silenced (web.py)
_.do_GET  # http.server dispatches a GET request (web.py)
_.do_POST  # http.server dispatches a POST request (web.py)
_.close_connection  # http.server reads it after the reply (web_handler.py)
_._headers_buffer  # http.server keeps unsent headers here (web_handler.py)

# pywebview: event hooks the desktop window adds handlers to (desktop.py).
_.loaded  # window.events.loaded
_.initialized  # window.events.initialized

# Route methods: web_routes.py names them in GET_ROUTES and POST_ROUTES as
# strings, and web_dispatch.py calls them with getattr.
_._get_ping
_._get_logout
_._get_forgot
_._get_download
_._get_pictures
_._get_picture
_._get_db
_._get_admin
_._get_demo
_._get_main
_._post_not_found
_._post_setup
_._post_forgot
_._post_login
_._post_picture_upload
_._post_db
_._post_admin
_._post_devices
_._post_preview
_._post_generate
_._post_quick_save
_._post_quick_print
_._post_print
_._post_pickdir
_._post_open

# The legacy print path (Word/WPS to PDF); CODING_STANDARDS "This app" 8: it
# is removed only on the owner's say.
_.to_pdf  # output.py

# One of the two account roles (roles.py); the code writes the same word as
# the literal "operator" in auth.py and web_post_admin.py, and tests use it.
_.OPERATOR

# Seams the tests call so they can check one step on its own.
_.raw_machine_id  # pc_identity.py: tests/test_access_licence_state.py
_.forget_machine_code  # pc_identity.py: tests/test_pc_code_stable.py
_.for_device  # ui_settings.py: tests/test_settings_report.py
_._has_machine  # web_dbchoice.py: tests/test_web_choices.py
