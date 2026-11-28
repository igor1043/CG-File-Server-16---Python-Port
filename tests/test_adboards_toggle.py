import hashlib
import json
import shutil
import struct
import tempfile
import os
import unittest
from pathlib import Path

from server16_py.adboards_catalog import DB_PATH, META_PATH, FifaDatabase
from server16_py.adboards_runtime import BASE, CONFIG, STATE, publish
from server16_py.ini_file import SessionIniFile, module_setting_enabled


GAME_FIXTURE=Path(os.environ.get('SERVER16_TEST_GAME_ROOT',str(Path(__file__).resolve().parents[1]/'install_data')))
@unittest.skipUnless((GAME_FIXTURE/DB_PATH).is_file(),'Installed game fixture required: SERVER16_TEST_GAME_ROOT')
class AdboardsToggleTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        installed=GAME_FIXTURE
        for relative in (DB_PATH,META_PATH):
            destination=self.root/relative
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(installed/relative,destination)
        self.original=(self.root/DB_PATH).read_bytes()
        db=FifaDatabase(self.root,include_all_tables=True)
        self.teams=sorted(row['teamid'] for row in db.rows('teams',['teamid']) if row['teamid']>0)[:3]
        self.ini=self.root/CONFIG;self.ini.parent.mkdir(parents=True)
        self.ini.write_text(''.join(f'[time:{team}]\npasta=boards\ntoggle_test=451\n\n' for team in self.teams))
        self.asset=self.root/'boards/adboard_toggle_test.big';self.asset.parent.mkdir()
        index=b'BIG4'+struct.pack('<I',33)+struct.pack('>II',1,32)+struct.pack('>II',32,1)+b'0\0'+bytes(6)
        self.asset.write_bytes(index+b'x')
        self.settings=self.root/'FSW/settings.ini';self.settings.write_text('[modules]\nStadium=1\n')

    def publish(self,enabled):
        return publish(self.root,self.root,self.ini,lambda *args:None,lambda:False,enabled=enabled)

    def linked_teams(self):
        db=FifaDatabase(self.root,include_all_tables=True)
        ids={row['adsponserid'] for row in db.rows('sponsors',['name','adsponserid']) if row['name']=='toggle_test'}
        return {row['teamid'] for row in db.rows('teamsponsorlinks',['teamid','adsponserid']) if row['adsponserid'] in ids}

    def test_missing_switch_defaults_off_and_leaves_native_database_untouched(self):
        self.assertFalse(module_setting_enabled(SessionIniFile(self.settings),'Adboards'))
        self.assertEqual(self.publish(False),{})
        self.assertEqual((self.root/DB_PATH).read_bytes(),self.original)
        self.assertFalse((self.root/'data/ui/game/adboards/adboard_toggle_test.big').exists())

    def test_on_off_on_restores_base_without_duplicates(self):
        self.assertEqual(set(self.publish(True)),set(map(str,self.teams)))
        first=(self.root/DB_PATH).read_bytes()
        self.assertEqual(self.linked_teams(),set(self.teams))
        self.assertEqual(self.publish(False),{})
        self.assertEqual((self.root/DB_PATH).read_bytes(),self.original)
        self.assertFalse(self.linked_teams())
        self.publish(True)
        self.assertEqual((self.root/DB_PATH).read_bytes(),first)
        self.publish(False)
        self.assertEqual((self.root/DB_PATH).read_bytes(),self.original)

    def test_off_does_not_require_the_big_or_configuration_to_still_exist(self):
        self.publish(True);self.asset.unlink();self.ini.unlink()
        self.assertEqual(self.publish(False),{})
        self.assertEqual((self.root/DB_PATH).read_bytes(),self.original)

    def test_existing_managed_registrations_can_be_disabled_after_upgrade(self):
        self.publish(True)
        # Older releases may already have these registrations in their baseline.
        (self.root/STATE).unlink();(self.root/BASE).unlink()
        self.publish(True)
        before=FifaDatabase(self.root,include_all_tables=True)
        self.publish(False)
        after=FifaDatabase(self.root,include_all_tables=True)
        self.assertFalse(self.linked_teams())
        self.assertEqual(before.tables['teamsponsorlinks']['rows']-after.tables['teamsponsorlinks']['rows'],3)
        self.assertFalse(json.loads((self.root/STATE).read_text())['enabled'])


if __name__=='__main__':unittest.main()
