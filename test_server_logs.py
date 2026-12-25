import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from util import servermanager as manager


class StartupLogTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        variables = patch.multiple(
            manager, __data_path=None, __server_exe=None, __default_cfg=None, __servers={}
        )
        variables.start()
        self.addCleanup(variables.stop)
        for name in ("first", "second"):
            config = self.root / "atsms" / name
            config.mkdir(parents=True)
            (config / "server.sii").write_text('lobby_name: "Test"')
        self.log = self.root / "server.log.atsms" / "first" / "server.txt"
        self.log.parent.mkdir(parents=True)

    def start(self):
        with patch.object(manager, "start_server") as launch:
            manager.init_manager("server.exe", str(self.root), "default.sii")
        self.assertCountEqual([call.args[0] for call in launch.call_args_list], ["first", "second"])

    def test_unreadable_log_is_preserved_and_replaced(self):
        original = b"first line\n" + b"X" * 70000 + b"\x81\xff"
        self.log.write_bytes(original)
        with patch("builtins.open", self.utf8_open):
            self.start()
            self.assertEqual(manager.get_logs("first"), ["[atsm] ATSMS launched"])
        backups = list(self.log.parent.glob("server.txt.old.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), original)

    @staticmethod
    def utf8_open(path, mode):
        return Path(path).open(mode, encoding="utf-8")

    def test_locked_backup_does_not_block_other_servers(self):
        self.log.write_bytes(b"\xff")
        with patch("builtins.open", self.utf8_open), patch.object(
            manager.os, "rename", side_effect=PermissionError("locked")
        ):
            self.start()
            self.assertEqual(manager.get_logs("first"), [])
        self.assertEqual(self.log.read_bytes(), b"\xff")

    def test_healthy_log_and_missing_server_directory(self):
        self.log.write_text("Players: 4\n")
        self.start()
        self.assertEqual(manager.get_logs("first"), ["Players: 4", "[atsm] ATSMS launched"])
        self.assertEqual(manager.get_logs("second"), [])
        self.assertEqual(list(self.log.parent.iterdir()), [self.log])

    def test_directory_named_server_txt_is_not_renamed(self):
        self.log.mkdir()
        self.start()
        self.assertTrue(self.log.is_dir())
        self.assertEqual(manager.get_logs("first"), [])

    def test_log_recovery_does_not_require_auto_start(self):
        self.log.write_bytes(b"\xff")
        previous = self.log.with_name("server.txt.old.previous")
        previous.write_bytes(b"older log")
        with patch("builtins.open", self.utf8_open):
            manager.init_manager("server.exe", str(self.root), "default.sii", start_servers=False)
            self.assertEqual(manager.get_logs("first"), ["[atsm] ATSMS launched"])
        self.assertEqual(previous.read_bytes(), b"older log")
