from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_install_script_uses_python_module_pip_for_project_install():
    script = (ROOT / "install.sh").read_text()

    assert "python3 -m pip install -e ." in script
    assert "\npip install -e ." not in script


def test_install_script_verifies_web_tool_dependencies():
    script = (ROOT / "install.sh").read_text()

    assert "Verifying web tool dependencies" in script
    assert "import aiohttp" in script
    assert "import html2text" in script
