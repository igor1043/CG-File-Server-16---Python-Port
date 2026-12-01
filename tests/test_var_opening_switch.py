from pathlib import Path
import tempfile
import unittest

from server16_py.native_feature_switch import VarOpeningSwitch


class VarOpeningSwitchTests(unittest.TestCase):
    def installed(self, directory):
        switch = VarOpeningSwitch(directory)
        for name in (switch.module, 'server16_overlay/cgfs16_overlay.dll'):
            path = switch.mods / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        switch.ini.parent.mkdir(parents=True, exist_ok=True)
        return switch

    def test_only_opening_changes_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            switch = self.installed(directory)
            original = b'; keep\r\n[scenes]\r\nenabled=1\r\n[var_opening]\r\nenabled=1 ; opening\r\nvideo=1\r\n[var_review]\r\nenabled=1\r\n'
            switch.ini.write_bytes(original)
            switch.set_enabled(False)
            self.assertEqual(switch.ini.read_bytes(), original.replace(b'enabled=1 ; opening', b'enabled=0 ; opening'))
            self.assertFalse(VarOpeningSwitch(directory).enabled())
            switch.set_enabled(True)
            self.assertTrue(switch.enabled())
            self.assertEqual(switch.ini.read_bytes(), original)

    def test_old_install_can_add_only_missing_section(self):
        with tempfile.TemporaryDirectory() as directory:
            switch = self.installed(directory)
            original = b'[scenes]\nenabled=1\n[var_review]\nenabled=1\n'
            switch.ini.write_bytes(original)
            self.assertFalse(switch.enabled())
            switch.set_enabled(True)
            self.assertTrue(switch.enabled())
            self.assertTrue(switch.ini.read_bytes().startswith(original))

    def test_encoding_and_missing_key_preserve_other_settings(self):
        for encoding in ('utf-8-sig', 'cp1252'):
            with self.subTest(encoding=encoding), tempfile.TemporaryDirectory() as directory:
                switch = self.installed(directory)
                text = '; configuração\r\n[var_opening]\r\nvideo=1\r\n[var_review]\r\nenabled=1\r\n'
                switch.ini.write_bytes(text.encode(encoding))
                switch.set_enabled(True)
                self.assertTrue(switch.enabled())
                self.assertEqual(switch.ini.read_bytes().decode(encoding), text.replace('[var_opening]\r\n', '[var_opening]\r\nenabled=1\r\n'))

    def test_missing_dll_or_invalid_value_does_not_overwrite_config(self):
        with tempfile.TemporaryDirectory() as directory:
            switch = self.installed(directory)
            switch.ini.write_bytes(b'[var_opening]\nenabled=wrong\n')
            with self.assertRaises(ValueError): switch.set_enabled(False)
            self.assertEqual(switch.ini.read_bytes(), b'[var_opening]\nenabled=wrong\n')
            (switch.mods / switch.module).unlink()
            with self.assertRaises(FileNotFoundError): switch.set_enabled(True)


if __name__ == '__main__': unittest.main()
