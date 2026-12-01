from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'static/app.js').read_text(encoding='utf-8')

def test_role_labels_keep_existing_permission_keys():
    assert "manager:'Supervisor'" in APP
    assert "seller:'Vendedor'" in APP
    assert APP.count("esc(svRoleLabel(session.user?.role))") == 2
    assert "badge(svRoleLabel(u.role))" in APP
    assert "['seller','administrative','manager','technician','viewer','admin'].map(role=>[role,svRoleLabel(role)])" in APP
    assert "['manager','Gestor']" not in APP

def test_prospecting_is_last_in_commercial_menu():
    menu = next(line for line in APP.splitlines() if "['COMERCIAL',[" in line)
    ids = re.findall(r"\['([^']+)','[^']+'\]", menu)
    assert ids == ['leads','pipeline','proposals','calendar','solarcalc','marketplace','prospecting']
    assert "app.js?v=347-role-labels" in (ROOT / 'static/index.html').read_text(encoding='utf-8')
