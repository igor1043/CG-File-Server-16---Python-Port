import ast
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from server16_py.cloth_motion_switch import ClothMotionSwitch

class ClothMotionSwitchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.switch=ClothMotionSwitch(self.root);self.switch.ini_path.parent.mkdir(parents=True)
        self.switch.dll_path.write_bytes(b'fixture DLL')
        self.list_before=b'# mod list\r\nother\\module.dll\r\ncloth_motion\\cloth_motion.dll\r\nlast\\module.dll\r\n'
        self.ini_before=b'[other]\r\nenabled=0\r\n[cloth_motion]\r\n; keep tuning\r\nenabled=1\r\nsolver_hz=120\r\n'
        self.switch.list_path.write_bytes(self.list_before);self.switch.ini_path.write_bytes(self.ini_before)
    def tearDown(self):self.temp.cleanup()
    def test_off_on_preserves_other_modules_and_tuning(self):
        self.assertTrue(self.switch.enabled());self.switch.set_enabled(False);self.assertFalse(self.switch.enabled())
        self.assertEqual(self.switch.list_path.read_bytes().count(b'cloth_motion\\cloth_motion.dll'),1)
        self.assertIn(b'; keep tuning\r\nenabled=0\r\nsolver_hz=120',self.switch.ini_path.read_bytes())
        self.switch.set_enabled(True);self.assertTrue(ClothMotionSwitch(self.root).enabled())
        self.assertEqual(self.switch.ini_path.read_bytes(),self.ini_before)
    def test_scope_persists_independently_of_master_switch(self):
        self.assertEqual(self.switch.scene_mask(), 7)
        self.switch.scope_path.write_text('[cloth_motion]\nreplay_only=1\n')
        self.assertEqual(self.switch.scene_mask(), 6)
        for value in range(8):
            self.switch.set_options(changed=7, values=value)
            self.switch.set_enabled(False)
            self.assertEqual(ClothMotionSwitch(self.root).scene_mask(), value)
            self.switch.set_enabled(True)
            self.assertEqual(self.switch.scene_mask(), value)
        self.assertEqual(self.switch.ini_path.read_bytes(), self.ini_before)

    def test_launcher_menu_before_game_directory_detection(self):
        import tkinter as tk
        from tkinter import ttk
        from types import SimpleNamespace

        window = tk.Tk()
        window.withdraw()
        try:
            note = ttk.Label(window)
            note.grid()
            app = SimpleNamespace(base_dir=self.root / "launcher", cloth_physics_note=note,
                                  settings=SimpleNamespace(language="pt"))
            enabled = tk.BooleanVar(master=window, value=False)
            ClothMotionSwitch.add_scope_menu(app, window, enabled)
            button = next(item for item in window.winfo_children() if isinstance(item, ttk.Menubutton))
            self.assertFalse(button.winfo_manager())

            app.exedir = self.root
            self.switch.set_options(changed=7, values=4)
            enabled.set(True)
            self.assertEqual(button.winfo_manager(), "grid")
            self.assertIn("1/3", button["text"])
            menu = button.nametowidget(str(button["menu"]))
            window.tk.call(menu["postcommand"])
            menu.invoke(0)
            self.assertEqual(self.switch.scene_mask(), 5)
            self.assertEqual(menu.type(1), 'checkbutton')
            menu.invoke(1)
            self.assertEqual(self.switch.scene_mask(), 7)
            menu.invoke(2)
            self.assertEqual(self.switch.scene_mask(), 3)
            self.assertFalse(app.base_dir.exists())
        finally:
            window.destroy()

    def test_overlay_scope_navigation(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from server16_py.match_hub_panel import MatchHubPanel
        app = SimpleNamespace(exedir=self.root, base_dir=self.root, _resolve_fifa_pid=lambda: None)
        selector = SimpleNamespace(app=app, render=Mock(), context=1, _context=lambda: 1,
                                   match_eligible=lambda: True)
        panel = MatchHubPanel(selector)
        panel.page = "graphics"
        panel.activate(0)
        self.assertEqual(panel.page, "cloth")
        panel.handle(16, 3)
        self.assertEqual(self.switch.scene_mask(), 5)
        panel.handle(16, 1)
        self.assertFalse(self.switch.enabled())
        panel.handle(16, 4)
        self.assertEqual(self.switch.scene_mask(), 1)
        panel.handle(16, 1)
        self.assertTrue(self.switch.enabled())
        self.assertEqual(self.switch.scene_mask(), 1)
        left, top, _, _ = panel.child.targets()[1]
        panel.handle(8, (top+2)<<16 | (left+2))
        self.assertEqual(self.switch.scene_mask(), 0)
        panel.handle(7, 0)
        self.assertEqual(panel.page, "graphics")

    def test_duplicates_and_slashes(self):
        self.switch.list_path.write_bytes(self.list_before+b'CLOTH_MOTION/CLOTH_MOTION.DLL\r\n')
        self.switch.set_enabled(True)
        self.assertEqual(self.switch.list_path.read_bytes().lower().count(b'cloth_motion'),2)
    def test_unconfigured_starts_off_and_explicit_choice_survives_reopen(self):
        for data in (b'[other]\nenabled=1\n',b'[cloth_motion]\nsolver_hz=120\n',
                     b'[cloth_motion]\nenabled=invalid\n',b'[cloth_motion]\nenabled=0\n'):
            self.switch.ini_path.write_bytes(data)
            self.assertFalse(ClothMotionSwitch(self.root).enabled())
        self.switch.set_enabled(True)
        self.assertTrue(ClothMotionSwitch(self.root).enabled())
        self.switch.set_enabled(False)
        self.assertFalse(ClothMotionSwitch(self.root).enabled())
    def test_missing_payload_does_not_modify_list(self):
        self.switch.dll_path.unlink()
        with self.assertRaises(FileNotFoundError):self.switch.set_enabled(True)
        self.assertEqual(self.switch.list_path.read_bytes(),self.list_before)
        self.switch.set_enabled(False);self.assertFalse(self.switch.enabled())
    def test_write_failure_restores_prior_setting(self):
        import server16_py.cloth_motion_switch as module
        original=module._atomic
        def failing(path,data):
            if path==self.switch.list_path:raise OSError('simulated write failure')
            original(path,data)
        with patch.object(module,'_atomic',side_effect=failing):
            with self.assertRaises(OSError):self.switch.set_enabled(False)
        self.assertEqual(self.switch.ini_path.read_bytes(),self.ini_before)
        self.assertEqual(self.switch.list_path.read_bytes(),self.list_before)
    def test_real_ui_handler_persists_without_a_window(self):
        source=Path(__file__).resolve().parents[1]/'server16_py/app.py';tree=ast.parse(source.read_text(encoding='utf-8-sig'))
        methods=[node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name in {'_on_module_toggle','module_enabled'}]
        self.assertEqual(len(methods),2)
        namespace={'ClothMotionSwitch':ClothMotionSwitch}
        future=ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[future]+methods,type_ignores=[])),str(source),'exec'),namespace)
        class FakeApp:
            exedir=self.root
            module_states={}
            def log(self,*args):pass
        class Var:
            def get(self):return False
        app=FakeApp();namespace['_on_module_toggle'](app,'ClothPhysics',Var())
        self.assertFalse(namespace['module_enabled'](app,'ClothPhysics'))
        self.assertFalse(self.switch.enabled())

if __name__=='__main__':unittest.main()
