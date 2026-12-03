from pathlib import Path
from unittest.mock import patch
import tools.vscode as vscode
from registry import Registry
from router import GROUP_TOOLS, configure_available_tools

def test_vscode_tools_registered_and_routed():
    r=Registry(); configure_available_tools(r.names())
    expected={"vscode_status","vscode_open","vscode_open_file","vscode_extensions"}
    assert expected.issubset(set(r.names()))
    assert expected.issubset(set(GROUP_TOOLS["vscode"]))

def test_vscode_open_validates_path(tmp_path):
    assert vscode.vscode_open(str(tmp_path))["path"] == str(tmp_path.resolve())

def test_vscode_open_file_validates_file(tmp_path):
    f=tmp_path/"app.py"; f.write_text("print('ok')")
    with patch.object(vscode, "_run", return_value={"ok":True}):
        out=vscode.vscode_open_file(str(f), 4, 2)
    assert out["ok"] and out["line"] == 4 and out["column"] == 2

def test_vscode_no_credentials_in_schemas():
    for name, entry in vscode.TOOLS.items():
        props=entry["schema"]["parameters"].get("properties", {})
        assert not any(k in props for k in ("token","password","secret","credential"))
