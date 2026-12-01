import ast
import ctypes
from pathlib import Path
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from server16_py.memory_access import Memory


class ProcessLifecycleTests(unittest.TestCase):
    def app(self, running, attached=False, code=0, keep=False):
        path=Path(__file__).resolve().parents[1]/'server16_py/app.py'
        tree=ast.parse(path.read_text(encoding='utf-8-sig'))
        method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='poll_process')
        psutil=SimpleNamespace(process_iter=lambda attrs:[SimpleNamespace(info={'name':'fifa16.exe'})] if running else [])
        namespace={'psutil':psutil,'Path':Path,'time':time,'sys':sys}
        exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),namespace)
        cls=type('App',(),{'poll_process':namespace['poll_process']})
        app=cls();app._closing=False;app._attached_once=True;app.MP='fifa16';app.fifaEXE='fifa16.exe'
        app.offsets=SimpleNamespace(is_configured=lambda:True)
        app.memory=SimpleNamespace(attack=Mock(return_value=attached),process_id=123,exit_code=Mock(return_value=code),close=Mock())
        app.settings=SimpleNamespace(keep_open_on_game_close=keep)
        app._startup_diagnostics=SimpleNamespace(attach=Mock(),game_exit_seen=Mock(return_value=False))
        app.accent='blue';app.gold='gold';app.error='red';app.lastpagename=''
        for name in ('_sync_page_banner','_set_process_status','status_text','log','after','on_close',
                     '_restore_native_runtime_assets','_clear_live_context','_reset_team_entrance','_reset_chants_state','update_page_name'):
            setattr(app,name,Mock())
        return app

    def test_failed_attachment_to_live_fifa_never_ends_or_restores_session(self):
        app=self.app(True);app.poll_process()
        app.on_close.assert_not_called();app._restore_native_runtime_assets.assert_not_called()
        app.memory.close.assert_not_called();self.assertTrue(app._attached_once)
        app.after.assert_called_once()

    def test_crash_handler_exit_zero_still_keeps_server_open(self):
        app=self.app(False,code=0,keep=False)
        app._startup_diagnostics.game_exit_seen.return_value=True
        app.poll_process()
        app.on_close.assert_not_called()

    def test_unknown_exit_does_not_restore_assets(self):
        app=self.app(False,code=None);app.poll_process()
        app._restore_native_runtime_assets.assert_not_called()

    def test_abnormal_or_unknown_exit_keeps_server_even_with_auto_close_selected(self):
        for code in (0x1337,0xc0000005,None):
            with self.subTest(code=code):
                app=self.app(False,code=code);app.poll_process()
                app.on_close.assert_not_called();app.memory.close.assert_called_once()
                app._startup_diagnostics.game_exit_seen.assert_called_once_with(code)

    def test_confirmed_normal_exit_still_respects_close_preference(self):
        app=self.app(False,code=0,keep=False);app.poll_process();app.on_close.assert_called_once()
        app=self.app(False,code=0,keep=True);app.poll_process();app.on_close.assert_not_called()

    def test_real_windows_exit_code_is_available_without_reading_game_memory(self):
        child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(.3);raise SystemExit(37)'],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        memory=Memory()
        try:
            memory.process_handle=memory.kernel32.OpenProcess(0x1000,False,child.pid)
            self.assertTrue(memory.process_handle);self.assertIsNone(memory.exit_code())
            child.wait(5);self.assertEqual(memory.exit_code(),37)
        finally:
            if child.poll() is None:child.terminate();child.wait(3)
            memory.close()


if __name__=='__main__':unittest.main()
