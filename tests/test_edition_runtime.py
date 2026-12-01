import tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
import server16_py as features
from server16_py.edition_runtime import preferences,activate,ControllerLease,InstanceAlreadyRunning


class EditionTests(unittest.TestCase):
    def test_preferences_are_separate_and_legacy_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'runtime').mkdir()
            legacy=root/'runtime/settings.json';legacy.write_text('{"KEEP_OPEN_ON_GAME_CLOSE":false,"LANGUAGE":"pt"}')
            for edition in ('v12','goat-v2'):
                with patch.object(features,'EDITION_ID',edition):
                    target=preferences(root);self.assertIn(edition,target.parts)
                    data=json.loads(target.read_text());self.assertTrue(data['KEEP_OPEN_ON_GAME_CLOSE'])
                    self.assertEqual(data['LANGUAGE'],'pt')
            self.assertFalse(json.loads(legacy.read_text())['KEEP_OPEN_ON_GAME_CLOSE'])

    def test_v12_never_changes_database_or_saved_advanced_choices(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for path in ('data/db/fifa_ng_db.db','ModCarrerMode/config/stadium_nets.json','ModCarrerMode/config/stadium_pitch.json'):
                p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'Preserve')
            route=root/'data/fifarna/lua/assets/server16_nets.lua';route.parent.mkdir(parents=True);route.write_bytes(b'custom route')
            with patch.object(features,'EDITION_ID','v12'),patch.object(features,'HELPER_EXECUTABLE','Server16Python.exe'):
                activate(root)
            self.assertEqual(route.read_bytes(),b'Server16NetProfiles = {}\n')
            self.assertIn('helper_executable=Server16Python.exe',(root/'ModCarrerMode/config/edition.ini').read_text())
            self.assertEqual((root/'data/db/fifa_ng_db.db').read_bytes(),b'Preserve')
            self.assertEqual((root/'ModCarrerMode/config/stadium_nets.json').read_bytes(),b'Preserve')

    def test_only_one_controller_for_same_game_but_distinct_game_is_allowed(self):
        with tempfile.TemporaryDirectory() as folder:
            first=ControllerLease(folder)
            try:
                with self.assertRaises(InstanceAlreadyRunning):ControllerLease(folder)
                second=ControllerLease(Path(folder)/'other');second.close()
            finally:first.close()
            third=ControllerLease(folder);third.close()


if __name__=='__main__':unittest.main()
