import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch, call

spec = importlib.util.spec_from_file_location("backup", Path(__file__).with_name("prepare_render_migration.py"))
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


class LocalBackup(unittest.TestCase):
    def run_case(self, mismatch=False, fail_connect=False):
        fingerprint = ("wallet", 123, "cluster-start-time")
        source = MagicMock()
        source.__enter__.return_value = source
        source.info.server_version = 160011
        source.info.port = 5432
        source.execute.side_effect = [SimpleNamespace(fetchone=lambda: fingerprint),
                                     SimpleNamespace(fetchone=lambda: (5432,))]
        admin = MagicMock()
        admin.info.server_version = 160011
        admin.execute.return_value.fetchone.return_value = ("wrong", 987, "other") if mismatch else fingerprint
        connector = MagicMock(side_effect=[source, PermissionError() if fail_connect else admin])
        with patch.dict(sys.modules, {"psycopg": SimpleNamespace(connect=connector)}), patch.object(
                backup.Path, "exists", return_value=True), patch("pwd.getpwnam", return_value=SimpleNamespace(
                    pw_uid=111, pw_gid=222)), patch.object(backup.shutil, "which", return_value="/usr/sbin/runuser"), patch.object(
                    backup.os, "geteuid", return_value=0), patch.object(backup.os, "getegid", return_value=0), patch.object(
                    backup.os, "seteuid") as uid, patch.object(backup.os, "setegid") as gid:
            if fail_connect:
                with self.assertRaises(PermissionError):
                    backup.backup_connection("postgresql://app:secret@localhost/wallet", {"host":"localhost"}, True)
            elif mismatch:
                with self.assertRaises(backup.BackupError):
                    backup.backup_connection("postgresql://app:secret@localhost/wallet", {"host":"localhost"}, True)
                admin.close.assert_called_once()
            else:
                result, env, prefix = backup.backup_connection(
                    "postgresql://app:secret@localhost/wallet", {"host":"localhost"}, True)
                self.assertIs(result, admin)
                self.assertEqual(env["PGUSER"], "postgres")
                self.assertEqual(env["PGDATABASE"], "wallet")
                self.assertNotIn("PGPASSWORD", env)
                self.assertEqual(prefix, ["/usr/sbin/runuser", "-u", "postgres", "--"])
            self.assertEqual(uid.call_args_list, [call(111), call(0)])
            self.assertEqual(gid.call_args_list, [call(222), call(0)])

    def test_success_and_credential_separation(self):
        self.run_case()

    def test_uid_restored_on_connection_failure(self):
        self.run_case(fail_connect=True)

    def test_unrelated_cluster_rejected(self):
        self.run_case(mismatch=True)

    def test_remote_source_never_redirected(self):
        with patch.dict(sys.modules, {"psycopg": SimpleNamespace(connect=MagicMock())}):
            with self.assertRaises(backup.BackupError):
                backup.backup_connection("postgresql://remote/wallet", {"host":"remote"}, True)


class FinalBackup(unittest.TestCase):
    def test_default_does_not_stop_service(self):
        with patch.object(backup.subprocess, "run") as run:
            with backup.pause_source(False):
                pass
            run.assert_not_called()

    def test_success_keeps_source_paused(self):
        with patch.object(backup.subprocess, "run") as run, patch.object(
                backup.subprocess, "check_output", return_value="inactive\n"):
            with backup.pause_source(True):
                pass
            self.assertEqual(run.call_args_list, [call(["systemctl", "stop", "nyan-wallet"], check=True)])

    def test_failure_restarts_source(self):
        with patch.object(backup.subprocess, "run") as run, patch.object(
                backup.subprocess, "check_output", return_value="inactive\n"):
            with self.assertRaises(backup.BackupError):
                with backup.pause_source(True):
                    raise backup.BackupError("dump failed")
            self.assertEqual(run.call_args_list[-1], call(["systemctl", "start", "nyan-wallet"], check=True))

    def test_unclean_stop_restarts_and_does_not_dump(self):
        with patch.object(backup.subprocess, "run") as run, patch.object(
                backup.subprocess, "check_output", return_value="active\n"):
            with self.assertRaises(backup.BackupError):
                with backup.pause_source(True):
                    self.fail("must not start the final dump")
            self.assertEqual(run.call_args_list[-1], call(["systemctl", "start", "nyan-wallet"], check=True))


if __name__ == "__main__":
    unittest.main()
