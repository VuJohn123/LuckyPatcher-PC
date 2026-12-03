"""Test plugin manager — load từ thư mục."""
import os
import sys
import tempfile

from core.plugin_manager import PluginManager


def test_empty_plugin_dir():
    with tempfile.TemporaryDirectory() as tmp:
        pm = PluginManager(plugin_dir=tmp)
        assert pm.get_all_modes() == {}


def test_load_valid_plugin():
    with tempfile.TemporaryDirectory() as tmp:
        # Tạo plugin directory với __init__.py và 1 plugin
        os.makedirs(os.path.join(tmp, "plugins"))
        with open(os.path.join(tmp, "plugins", "__init__.py"), "w") as f:
            f.write("")
        with open(os.path.join(tmp, "plugins", "demo.py"), "w") as f:
            f.write(
                "def register():\n"
                "    return {'name': 'Demo', 'patchers': {'demo_mode': 'x.Y'}}\n"
            )
        pm = PluginManager(plugin_dir=os.path.join(tmp, "plugins"))
        modes = pm.get_all_modes()
        assert "demo_mode" in modes


def test_framework_files_are_skipped():
    """base.py/manager.py are framework files, not plugins, and must be skipped.

    Loading them standalone raises (dataclass needs sys.modules; manager.py uses
    package-relative imports), so they must never be executed as plugins.
    """
    with tempfile.TemporaryDirectory() as tmp:
        plugins = os.path.join(tmp, "plugins")
        os.makedirs(plugins)
        with open(os.path.join(plugins, "base.py"), "w") as f:
            f.write(
                "from dataclasses import dataclass\n"
                "@dataclass\n"
                "class PluginInfo:\n"
                "    name: str\n"
            )
        with open(os.path.join(plugins, "manager.py"), "w") as f:
            f.write("from .base import PluginInfo\n")
        with open(os.path.join(plugins, "demo.py"), "w") as f:
            f.write(
                "def register():\n"
                "    return {'name': 'Demo', 'patchers': {'demo_mode': 'x.Y'}}\n"
            )

        pm = PluginManager(plugin_dir=plugins)
        modes = pm.get_all_modes()

        # Real plugin still loads...
        assert "demo_mode" in modes
        # ...and framework files were never imported as plugins.
        assert not any(
            n.startswith("_lp_plugin_base") or n.startswith("_lp_plugin_manager")
            for n in sys.modules
        )
