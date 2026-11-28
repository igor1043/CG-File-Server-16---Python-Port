import hashlib, io, json, shutil, struct, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from PIL import Image
from server16_py.net_assets import NetLibrary, sections, texture_names, texture_image, compile_mesh
from server16_py.net_customization import NetChoice, NetProfiles, prepare_bundled
from server16_py.net_settings_panel import NetSettingsPanel

import os
GAME=Path(os.environ.get('SERVER16_TEST_GAME_ROOT',str(Path(__file__).resolve().parents[1]/'install_data')))

@unittest.skipUnless((GAME/'FSW/GoalNet/goalnet_0.rx3').is_file(),'Installed game fixture required: SERVER16_TEST_GAME_ROOT')
class NetCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.library=NetLibrary(self.root);self.store=NetProfiles(self.root)
        self.app=SimpleNamespace(exedir=self.root,HID='1043',AID='1629',STADID='176',injID='176',curstad='Ground A',_kickoff_generation=1,module_enabled=lambda name:True,log=Mock())
        self.template=(GAME/'FSW/GoalNet/goalnet_0.rx3').read_bytes()
        p=self.root/'FSW/GoalNet/goalnet_0.rx3';p.parent.mkdir(parents=True);p.write_bytes(self.template)
    def add_model(self, name='1'):
        folder=self.root/'FSW/Goalpost/GoalpostModel'/name;folder.mkdir(parents=True,exist_ok=True)
        shutil.copy2(next((GAME/'FSW/Goalpost/GoalpostModel/1').glob('*.rx3')),folder/'model.rx3');return folder
    def add_mesh(self,name='Fine'):
        folder=self.root/'FSW/NetMesh'/name;folder.mkdir(parents=True,exist_ok=True)
        shutil.copy2(GAME/'FSW/NetMesh/Hex Small/net.png',folder/'net.png');return folder
    def test_new_folders_are_discovered_without_an_ini_registration(self):
        self.assertEqual(len(self.library.options('goal')),3);self.add_model()
        self.assertIn(('pack:1','Modelo 01'),self.library.options('goal'))
        self.add_model('New model');self.assertIn(('pack:New model','New model'),self.library.options('goal'))
        self.add_mesh();self.assertIn(('pack:Fine','Fine'),self.library.options('pattern'))
    def test_model_pack_with_generic_filename_and_changed_contents_gets_new_immutable_route(self):
        folder=self.add_model();path=folder/'model.rx3';before=path.read_bytes()
        first=self.library.resolve('goal','pack:1')['goal'];self.assertEqual((self.root/first).read_bytes(),before)
        data=bytearray(before);data[-1]^=1;path.write_bytes(data)
        second=self.library.resolve('goal','pack:1')['goal'];self.assertNotEqual(first,second)
        self.assertEqual((self.root/first).read_bytes(),before)
    def test_png_mesh_compilation_preserves_texture_directory_and_native_mips(self):
        folder=self.add_mesh();built=compile_mesh(self.template,folder/'net.png');before=sections(self.template);after=sections(built)
        self.assertEqual(texture_names(before),texture_names(after));self.assertEqual(len(before),len(after))
        old=[p[1] for p in before if p[0]==0x7A0B60DA];new=[p[1] for p in after if p[0]==0x7A0B60DA]
        self.assertEqual(old[0],new[0]);self.assertEqual(old[2],new[2]);self.assertEqual(new[1][5],2);self.assertEqual(new[3][5],7)
        for data in (new[1],new[3]):
            w,h=struct.unpack_from('<HH',data,8);levels=struct.unpack_from('<H',data,14)[0];at=32
            for level in range(levels):
                width,height=max(1,w>>level),max(1,h>>level);pitch=max(1,(width+3)//4)*16;rows=max(1,(height+3)//4)
                if level:self.assertEqual(struct.unpack_from('<4I',data,at),(pitch,rows,pitch*rows,0));at+=16
                at+=pitch*rows
            self.assertEqual(at,len(data));self.assertEqual(struct.unpack_from('<I',data)[0],len(data))
        image=texture_image(built,'goalnet_cm');self.assertEqual(image.size,(256,256));alpha=image.getchannel('A').getextrema();self.assertEqual(alpha[0],0);self.assertGreaterEqual(alpha[1],200)
    def test_mesh_cache_reuses_unchanged_source_and_rebuilds_only_after_edit(self):
        folder=self.add_mesh();first=self.library.resolve('pattern','pack:Fine');stamp=(self.root/first['mesh']).stat().st_mtime_ns
        second=self.library.resolve('pattern','pack:Fine');self.assertEqual(first,second);self.assertEqual((self.root/first['mesh']).stat().st_mtime_ns,stamp)
        with Image.open(folder/'net.png') as image:edited=image.convert('RGBA')
        edited.putpixel((0,0),(255,0,0,255));edited.save(folder/'net.png')
        self.assertNotEqual(self.library.resolve('pattern','pack:Fine')['mesh'],first['mesh'])
    def test_only_selected_categories_override_their_assets(self):
        self.add_model();self.add_mesh();choice=NetChoice('pack:Fine','pack:1',None)
        self.store.save('custom:ground a','Ground A',choice);self.store.publish(self.app)
        body=self.store.route.read_text();self.assertIn('mesh=',body);self.assertIn('goal=',body);self.assertNotIn('support=',body);self.assertNotIn('color=',body)
    def test_support_color_is_separate_from_net_color_and_front_frame_texture(self):
        folder=self.root/'FSW/Goalpost/GoalpostColor/blue';folder.mkdir(parents=True)
        shutil.copy2(next((GAME/'FSW/Goalpost/GoalpostColor/blue').glob('*.rx3')),folder/'specificnetsupportpost_0_0_textures.rx3')
        resolved=self.library.resolve('frame_texture','pack:blue');self.assertEqual(set(resolved),{'support'})
        self.store.save('custom:ground a','Ground A',NetChoice(frame_texture='pack:blue'));self.store.publish(self.app)
        body=self.store.route.read_text();self.assertIn('support=',body);self.assertNotIn('color=',body);self.assertNotIn('texture=',body)
    def test_bundled_goalpostgbd_is_kept_until_a_frame_override_is_selected(self):
        folder=self.add_model();stadium=self.root/'stadium';bundle=stadium/'GoalpostGBD';bundle.mkdir(parents=True)
        shutil.copy2(folder/'model.rx3',bundle/'specificgoalpost_0_0.rx3');prepare_bundled(self.app,stadium,'Ground A')
        self.store.publish(self.app);self.assertIn('goal=',self.store.route.read_text())
        self.app.curstad='Ground B';self.store.publish(self.app);self.assertNotIn('goal=',self.store.route.read_text())
        self.app.curstad='Ground A';self.app.AID='383';self.store.publish(self.app);self.assertNotIn('goal=',self.store.route.read_text())
    def test_explicit_frame_does_not_mix_with_bundled_frame_textures(self):
        self.add_model();self.app._net_bundled={'key':'custom:ground a','fixture':(1,'1043','1629'),'assets':{'texture':'old.rx3','support':'old_support.rx3'}}
        self.store.save('custom:ground a','Ground A',NetChoice(goal='pack:1'));self.store.publish(self.app)
        body=self.store.route.read_text();self.assertIn('goal=',body);self.assertNotIn('old.rx3',body);self.assertNotIn('old_support',body)
    def test_disabling_manual_customization_preserves_the_stadium_authors_bundle(self):
        self.add_model();self.store.save('custom:ground a','Ground A',NetChoice(goal=0))
        self.app._net_bundled={'key':'custom:ground a','fixture':(1,'1043','1629'),'assets':{'goal':'authored.rx3','support':'authored_support.rx3'}}
        self.app.module_enabled=lambda name:False;before=self.store.path.read_bytes();self.store.publish(self.app)
        body=self.store.route.read_text();self.assertIn('authored.rx3',body);self.assertIn('authored_support.rx3',body)
        self.assertNotIn('goalpost_0.rx3',body);self.assertEqual(self.store.path.read_bytes(),before)
    def test_missing_or_traversal_pack_does_not_change_configuration(self):
        self.store.save('native:192','Native',NetChoice(goal=0));before=self.store.path.read_bytes()
        for key in ('pack:Missing','pack:../outside'):
            with self.assertRaises((ValueError,FileNotFoundError)):self.store.save('native:192','Native',NetChoice(goal=key))
            self.assertEqual(self.store.path.read_bytes(),before)
    def test_legacy_native_preferences_still_load_and_reset_preserves_other_entries(self):
        self.store.save('native:192','Native',NetChoice(1,0,None));self.add_model()
        self.store.save('custom:ground a','Ground A',NetChoice(goal='pack:1'))
        self.assertEqual(self.store.choice('native:192'),NetChoice(1,0,None))
        self.store.save('custom:ground a','Ground A',NetChoice());self.assertEqual(self.store.choice('native:192').pattern,1)
    def test_gallery_keyboard_scroll_reaches_all_models_and_returns_selected_key(self):
        for index in range(1,12):self.add_model(str(index))
        selector=SimpleNamespace(app=self.app,context=(1,'1043','1629'),_context=lambda:(1,'1043','1629'),render=Mock(),show_menu=Mock(),close=Mock())
        panel=NetSettingsPanel(selector);panel.activate(1);picker=panel.picker
        for _ in range(20):picker.handle(5,0)
        self.assertEqual(picker.index,len(picker.options)-1);self.assertIn(picker.index,[i for i,_ in picker.tiles()])
        picker.handle(6,0);self.assertIsNone(panel.picker);self.assertEqual(panel.choice.goal,'pack:11')
    def test_truncated_rx3_is_rejected_before_publication(self):
        with self.assertRaises(ValueError):self.library.materialize(b'RX3l'+bytes(60))
        self.assertFalse((self.root/'data/sceneassets/server16_nets/packs').exists())
    def test_cgfs_ini_assignments_are_respected_without_a_new_local_registration(self):
        self.add_model();self.add_mesh()
        values={('stadiumgoalpost','Ground A'):'1',('stadiumnetmesh','Ground A'):'Fine'}
        self.app.settings_ini=SimpleNamespace(key_exists=lambda key,section:(section,key) in values,read=lambda key,section:values[(section,key)])
        choice=self.store.choice('custom:ground a',app=self.app,title='Ground A');self.assertEqual(choice.goal,'pack:1');self.assertEqual(choice.pattern,'pack:Fine')
        self.store.publish(self.app);self.assertIn('mesh=',self.store.route.read_text());self.assertIn('goal=',self.store.route.read_text())
        self.assertFalse(self.store.path.exists())
    def test_explicit_selection_has_priority_over_existing_cgfs_ini(self):
        self.add_model();values={('stadiumgoalpost','Ground A'):'1'}
        self.app.settings_ini=SimpleNamespace(key_exists=lambda key,section:(section,key) in values,read=lambda key,section:values[(section,key)])
        self.store.save('custom:ground a','Ground A',NetChoice(goal=0));self.store.publish(self.app)
        self.assertIn('goalpost_0.rx3',self.store.route.read_text());self.assertNotIn('/packs/',self.store.route.read_text())
    def test_missing_pack_clears_stale_route_and_strict_user_save_rejects_it(self):
        folder=self.add_model();self.store.save('custom:ground a','Ground A',NetChoice(goal='pack:1'));self.store.publish(self.app)
        (folder/'model.rx3').unlink();self.store.publish(self.app);self.assertNotIn('[176]',self.store.route.read_text())
        with self.assertRaises(FileNotFoundError):self.store.publish(self.app,strict=True)
    def test_other_team_and_competition_bundle_files_do_not_leak_into_the_fixture(self):
        folder=self.add_model();bundle=self.root/'stadium/GoalpostGBD';bundle.mkdir(parents=True)
        shutil.copy2(folder/'model.rx3',bundle/'specificgoalpost_383_0.rx3')
        shutil.copy2(folder/'model.rx3',bundle/'specificgoalpost_0_0_1175.rx3')
        self.app.TOURNAME='99';prepare_bundled(self.app,bundle.parent,'Ground A');self.assertFalse(self.app._net_bundled['assets'])
        self.app.TOURNAME='1175';prepare_bundled(self.app,bundle.parent,'Ground A');self.assertIn('goal',self.app._net_bundled['assets'])

if __name__=='__main__':unittest.main()
