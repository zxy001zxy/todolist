import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


PROJECT = Path(__file__).resolve().parents[1]


class LauncherTests(unittest.TestCase):
    def test_installed_mode_retires_only_unmodified_checkout_entries(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, config = root / "data", root / "config"
            env = dict(os.environ, HOME=tmp, XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(config),
                       PATH=tmp + os.pathsep + os.environ["PATH"])
            (root / "rijian-todo").symlink_to("/bin/true")
            script = PROJECT / "install-launcher.sh"
            menu = data / "applications/rijian-todo.desktop"
            login = config / "autostart/rijian-todo.desktop"
            subprocess.run([script], env=env, check=True, stdout=subprocess.DEVNULL)
            original = menu.read_bytes()
            disabled = login.read_text().replace("enabled=true", "enabled=false")
            login.write_text(disabled)
            for _ in range(2):
                subprocess.run([script, "--installed"], env=env, check=True, stdout=subprocess.DEVNULL)
            self.assertFalse(menu.exists())
            backup, = menu.parent.glob("rijian-todo.desktop.source.*")
            self.assertEqual(backup.read_bytes(), original)
            self.assertEqual(login.read_text(), disabled)

    def test_menu_and_login_are_independent_and_reinstallable(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp) / "应用 数据"
            config = Path(tmp) / "用户 配置"
            env = dict(os.environ, HOME=tmp, XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(config))
            menu = data / "applications/rijian-todo.desktop"
            login = config / "autostart/rijian-todo.desktop"

            def install():
                subprocess.run([PROJECT / "install-launcher.sh"], cwd=tmp, env=env,
                               check=True, stdout=subprocess.DEVNULL)

            install()
            menu_text = menu.read_text(encoding="utf-8")
            login_text = login.read_text(encoding="utf-8")
            self.assertFalse(menu.samefile(login))
            for entry in (menu_text, login_text):
                self.assertIn(f'Exec=/usr/bin/python3 -B "{PROJECT}/todo.py"', entry.splitlines())
                self.assertIn(f"Icon={PROJECT}/assets/rijian.svg", entry.splitlines())
            self.assertIn("X-GNOME-Autostart-enabled=true", login_text.splitlines())
            self.assertNotIn("X-GNOME-Autostart-enabled", menu_text)

            login.unlink()
            login.symlink_to(menu)
            install()
            self.assertFalse(login.is_symlink())
            self.assertEqual(menu.read_text(encoding="utf-8"), menu_text)
            self.assertEqual(login.read_text(encoding="utf-8"), login_text)
