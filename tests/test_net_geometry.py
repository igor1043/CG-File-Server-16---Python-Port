import struct,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from server16_py.asset_runtime import AssetRuntime
from server16_py.net_customization import NetProfiles,NetChoice
from server16_py.net_geometry import PRESETS,FIELDS,apply_for_app,restore,before_stadium
from server16_py.net_settings_panel import NetSettingsPanel

class FakeMemory:
    process_id=17;base_module=0x140000000
    def __init__(self):
        self.data=dict(zip((648,644,632,624),PRESETS['box']));self.writes=[];self.shift=0;self.fail=None
    def is_open(self):return True
    def resolve_pointer(self,base,offsets):return offsets[0]+self.shift
    def read_uint32(self,at):return self.data[at]
    def write_process_memory(self,at,data):
        if self.fail==at:self.fail=None;raise OSError('test blocked write')
        value=struct.unpack('<I',data)[0];self.data[at]=value;self.writes.append((at,value))
    def write_int(self,base,offsets,value):self.write_process_memory(self.resolve_pointer(base,offsets),struct.pack('<I',int(value)))

class NetGeometryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.memory=FakeMemory();self.store=NetProfiles(self.root)
        self.app=SimpleNamespace(exedir=self.root,STADID='192',curstad='',HID='1043',AID='1629',TOURROUNDID='0',_kickoff_generation=1,
            memory=self.memory,offsets=SimpleNamespace(ORINETDEPTHBASE=123,**{key:[value] for key,value in zip(FIELDS,(648,644,632,624))}),
            settings_ini=SimpleNamespace(key_exists=lambda *args:False),module_enabled=lambda name:True,log=Mock())
    def select(self,shape='veil'):self.store.save('native:192','Maracana',NetChoice(shape=shape))
    def values(self):return tuple(self.memory.data[at] for at in (648,644,632,624))
    def test_shape_is_independent_from_frame_weave_and_old_preferences(self):
        self.select();choice=self.store.choice('native:192');self.assertEqual(choice.shape,'veil');self.assertIsNone(choice.pattern);self.assertIsNone(choice.goal)
        self.store.save('native:192','Maracana',NetChoice(goal=1));self.assertIsNone(self.store.choice('native:192').shape)
        with self.assertRaises(ValueError):self.store.save('native:192','Maracana',NetChoice(shape='invalid'))
    def test_native_shape_and_depths_are_applied_without_changing_files(self):
        self.select();before=self.store.path.read_bytes();self.assertTrue(apply_for_app(self.app));self.assertEqual(self.values(),PRESETS['veil'])
        self.assertEqual(self.store.path.read_bytes(),before);self.assertEqual(len(self.memory.writes),4)
    def test_repeated_bumper_preserves_original_baseline_and_avoids_extra_writes(self):
        self.select();apply_for_app(self.app);self.assertTrue(apply_for_app(self.app));self.assertEqual(len(self.memory.writes),4)
        restore(self.app);self.assertEqual(self.values(),PRESETS['box'])
    def test_reset_and_module_disable_restore_native_values(self):
        for mode in ('reset','disable'):
            self.app.module_enabled=lambda name:True;self.select();apply_for_app(self.app)
            if mode=='reset':self.select(None)
            else:self.app.module_enabled=lambda name:False
            self.assertFalse(apply_for_app(self.app));self.assertEqual(self.values(),PRESETS['box'])
    def test_new_fixture_restores_before_stadium_preparation(self):
        self.select();apply_for_app(self.app);self.app._kickoff_generation+=1;before_stadium(self.app)
        self.assertEqual(self.values(),PRESETS['box']);self.assertIsNone(self.app._net_geometry_state)
    def test_game_updated_values_are_never_overwritten_by_old_snapshot(self):
        self.select();apply_for_app(self.app);self.memory.data[624]=0;before=self.values();restore(self.app)
        self.assertEqual(self.values(),before)
    def test_different_process_or_allocation_never_receives_old_snapshot(self):
        for mode in ('process','allocation'):
            self.memory=FakeMemory();self.app.memory=self.memory;self.select();apply_for_app(self.app);count=len(self.memory.writes)
            if mode=='process':self.memory.process_id=18
            else:self.memory.shift=1000
            restore(self.app);self.assertEqual(len(self.memory.writes),count)
    def test_unready_native_fields_cause_no_write(self):
        self.select();self.memory.data[648]=0;self.assertFalse(apply_for_app(self.app));self.assertFalse(self.memory.writes)
    def test_partial_write_failure_rolls_back_before_preserving_existing_ini_flow(self):
        self.select();self.memory.fail=632;self.assertFalse(apply_for_app(self.app));self.assertEqual(self.values(),PRESETS['box'])
    def test_gallery_selects_veil_without_modifying_other_parts(self):
        selector=SimpleNamespace(app=self.app,render=Mock(),context=(1,'1043','1629'),_context=lambda:(1,'1043','1629'))
        panel=NetSettingsPanel(selector);panel.choice=NetChoice(pattern=1,goal=0);panel.activate(7);panel.picker.handle(3,0);panel.picker.handle(6,0)
        self.assertEqual(panel.choice.shape,'veil');self.assertEqual(panel.choice.pattern,1);self.assertEqual(panel.choice.goal,0)
    def bumper(self):
        self.app.Nsource=self.root/'FSW/Nets';self.app.Ndest=self.root/'data/sceneassets/goalnet'
        self.app._set_display=Mock();self.app.display_value=lambda *args,**kwargs:'Net profile'
        self.app.settings_ini=SimpleNamespace(key_exists=lambda key,section:(key,section)==('192','stadiumnetid'),read=Mock(return_value=','.join(str(v) for v in PRESETS['box'])))
        runtime=AssetRuntime(self.app)
        with patch('server16_py.asset_runtime.extra_setup'):runtime.tv_bumper_page()
    def test_real_bumper_flow_respects_explicit_shape_over_the_original_ini(self):
        self.select();self.bumper();self.assertEqual(self.values(),PRESETS['veil']);self.app.settings_ini.read.assert_not_called()
    def test_real_bumper_flow_without_selection_keeps_the_original_ini(self):
        self.bumper();self.assertEqual(self.values(),PRESETS['box']);self.app.settings_ini.read.assert_called_once_with('192','stadiumnetid')

if __name__=='__main__':unittest.main()
