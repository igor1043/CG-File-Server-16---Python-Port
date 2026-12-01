import ast, tempfile, unittest, shutil, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from server16_py.presentation_assets import publish


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.file('FSW/ScoreBoard/overlays/overlay_1.big',b'Native overlay')
        self.file('FSW/ScoreBoard/globalcomponents/globalcomponents.big',b'Native components')

    def file(self,name,data):
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);return path

    def test_switch_removes_previous_only_assets_without_touching_tv_logo_or_other_ui(self):
        self.file('ScoreBoardGBD/A/game/overlays/overlay_77.big',b'Only A')
        self.file('ScoreBoardGBD/A/fonts/a.ttf',b'A font')
        self.file('ScoreBoardGBD/B/game/overlays/overlay_1.big',b'B replaces native')
        unrelated=self.file('data/ui/game/career/keep.big',b'Career UI')
        logo=self.file('data/ui/game/overlays/overlay_9105.big',b'Separate TV logo')
        publish(self.root,self.root/'ScoreBoardGBD/A',Mock())
        publish(self.root,self.root/'ScoreBoardGBD/B',Mock())
        self.assertFalse((self.root/'data/ui/game/overlays/overlay_77.big').exists())
        self.assertFalse((self.root/'data/ui/fonts/a.ttf').exists())
        self.assertEqual((self.root/'data/ui/game/overlays/overlay_1.big').read_bytes(),b'B replaces native')
        self.assertEqual(unrelated.read_bytes(),b'Career UI');self.assertEqual(logo.read_bytes(),b'Separate TV logo')

    def test_preexisting_pollution_is_backed_up_and_native_reset_is_idempotent(self):
        old=self.file('data/ui/game/globalcomponents/overlayComponents11/old.big',b'Old package')
        publish(self.root,None,Mock());self.assertFalse(old.exists())
        backup=self.root/'ModCarrerMode/backups/scoreboard-cleanup/initial/data/ui/game/globalcomponents/overlayComponents11/old.big'
        self.assertEqual(backup.read_bytes(),b'Old package')
        before={p.relative_to(self.root):p.read_bytes() for p in (self.root/'data/ui').rglob('*.big')}
        publish(self.root,None,Mock())
        self.assertEqual(before,{p.relative_to(self.root):p.read_bytes() for p in (self.root/'data/ui').rglob('*.big')})

    def test_incomplete_native_source_never_resets_folders(self):
        old=self.file('data/ui/game/overlays/overlay_77.big',b'Preserve')
        shutil.rmtree(self.root/'FSW/ScoreBoard/globalcomponents')
        with self.assertRaisesRegex(ValueError,'incompleta'):publish(self.root,None,Mock())
        self.assertEqual(old.read_bytes(),b'Preserve')

    def test_failed_verification_restores_previous_files(self):
        old=self.file('data/ui/game/overlays/overlay_77.big',b'Previous')
        from server16_py.presentation_assets import digest
        def wrong(path):
            return 'bad' if str(path).endswith('data\\ui\\game\\overlays\\overlay_1.big') else digest(path)
        with patch('server16_py.presentation_assets.digest',side_effect=wrong):
            with self.assertRaisesRegex(RuntimeError,'verificação'):publish(self.root,None,Mock())
        self.assertEqual(old.read_bytes(),b'Previous')
        self.assertFalse((self.root/'data/ui/game/overlays/overlay_1.big').exists())

    def test_fixture_waits_for_restore_before_scoreboard_and_retries_once_ready(self):
        path=Path(__file__).resolve().parents[1]/'server16_py/app.py'
        node=next(n for n in ast.walk(ast.parse(path.read_text('utf-8-sig'))) if isinstance(n,ast.FunctionDef) and n.name=='apply_all_runtime')
        namespace={};exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),namespace)
        cleanup=SimpleNamespace(pending=False)
        app=SimpleNamespace(_native_asset_cleanup=cleanup,HID='1',AID='2',TOURNAME='0',TOURROUNDID='0',STADID='149',_stadium_task_running=False,
            entrance_props_runtime=SimpleNamespace(prepare_match=Mock()),log=Mock(),_set_progress=Mock(),module_enabled=lambda x:True)
        app.apply_stadium_runtime=Mock(side_effect=lambda:setattr(cleanup,'pending',True))
        app.apply_scoreboard_runtime=Mock();app.apply_movie_runtime=Mock()
        apply=namespace['apply_all_runtime']
        self.assertFalse(apply(app));app.apply_scoreboard_runtime.assert_not_called();app.apply_movie_runtime.assert_not_called()
        self.assertFalse(apply(app));self.assertEqual(app.apply_stadium_runtime.call_count,1)
        cleanup.pending=False;app.apply_stadium_runtime.side_effect=None
        self.assertTrue(apply(app));app.apply_scoreboard_runtime.assert_called_once();app.apply_movie_runtime.assert_called_once()


if __name__=='__main__':unittest.main()
