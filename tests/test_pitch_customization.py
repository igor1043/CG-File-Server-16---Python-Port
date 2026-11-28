import hashlib,json,shutil,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from PIL import Image,ImageFont
from server16_py.pitch_customization import PitchLibrary,PitchProfiles,publish_for_app,install_routing,LUA
from server16_py.pitch_preview import render_preview,preview_path
from server16_py.pitch_settings_panel import PitchSettingsPanel
from server16_py.stadium_details_panel import StadiumDetailsPanel
from server16_py.prematch_panel import PrematchPanel
from server16_py.net_settings_panel import NetSettingsPanel
from server16_py.net_assets import unpack

import os
GAME=Path(os.environ.get('SERVER16_TEST_GAME_ROOT',str(Path(__file__).resolve().parents[1]/'install_data')))
@unittest.skipUnless((GAME/'FSW/PitchMowPattern/pitchmowpattern_0_textures.rx3').is_file(),'Installed game fixture required: SERVER16_TEST_GAME_ROOT')
class PitchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.source=self.root/'FSW/PitchMowPattern/pitchmowpattern_0_textures.rx3';self.source.parent.mkdir(parents=True)
        shutil.copy2(GAME/'FSW/PitchMowPattern/pitchmowpattern_0_textures.rx3',self.source)
        self.store=PitchProfiles(self.root);self.app=SimpleNamespace(exedir=self.root,HID='1043',AID='1629',STADID='176',injID='176',curstad='Ground A',_kickoff_generation=1,module_enabled=lambda n:True,log=Mock())
    def test_catalog_updates_from_actual_rx3s_and_ignores_unrelated_files(self):
        lib=PitchLibrary(self.root);self.assertEqual(lib.options(),[(None,'Padrão do estádio'),(0,'Estilo 000')])
        (self.source.parent/'0.png').write_bytes(b'not a grass style')
        shutil.copy2(self.source,self.source.with_name('pitchmowpattern_25_textures.rx3'))
        self.assertEqual([v for v,_ in PitchLibrary(self.root).options()],[None,0,25])
    def test_source_precedence_and_old_image_folder_fallback(self):
        fallback=self.root/'FSW/Images/PitchMowPattern';fallback.mkdir(parents=True)
        shutil.copy2(self.source,fallback/self.source.name)
        self.assertEqual(PitchLibrary(self.root).source(0),self.source)
        self.source.unlink();self.assertEqual(PitchLibrary(self.root).source(0),fallback/self.source.name)
    def test_stadium_preferences_and_restoring_default_are_independent(self):
        self.store.save('custom:ground a','Ground A',0);self.store.save('native:192','Native',0)
        self.store.save('custom:ground a','Ground A',None)
        self.assertIsNone(self.store.choice('custom:ground a'));self.assertEqual(self.store.choice('native:192'),0)
        self.assertEqual(PitchProfiles(self.root).choice('native:192'),0)
    def test_preparation_uses_immutable_content_and_does_not_replace_original(self):
        lib=PitchLibrary(self.root);original=self.source.read_bytes();first=lib.resolve(0)
        data=bytearray(unpack(original));data[-1]^=1;self.source.write_bytes(data);second=lib.resolve(0)
        self.assertNotEqual(first,second);self.assertEqual((self.root/first).read_bytes(),original)
        self.assertEqual(self.source.read_bytes(),bytes(data))
    def test_reused_stadium_slots_never_inherit_another_grounds_selection(self):
        self.store.save('custom:ground a','Ground A',0);self.store.publish(self.app)
        self.assertIn('[176]',self.store.route.read_text());self.assertIn('home=1043, away=1629',self.store.route.read_text())
        self.app.curstad='Ground B';self.store.publish(self.app);self.assertNotIn('[176]',self.store.route.read_text())
        self.app.curstad='Ground A';self.app.STADID=self.app.injID='261';self.store.publish(self.app)
        self.assertIn('[261]',self.store.route.read_text());self.assertNotIn('[176]',self.store.route.read_text())
    def test_native_preferences_are_published_before_a_fixture_is_known(self):
        self.store.save('native:192','Native',0);self.app.STADID='0';self.app.curstad=''
        self.store.publish(self.app);self.assertIn('[192]',self.store.route.read_text())
    def test_module_off_restores_fallback_without_erasing_preferences(self):
        self.store.save('custom:ground a','Ground A',0);before=self.store.path.read_bytes();self.app.module_enabled=lambda n:False
        self.store.publish(self.app);self.assertNotIn('[176]',self.store.route.read_text());self.assertEqual(before,self.store.path.read_bytes())
    def test_missing_asset_clears_route_and_strict_save_reports_failure(self):
        self.store.save('custom:ground a','Ground A',0);self.store.publish(self.app);self.source.unlink();self.store.publish(self.app)
        self.assertNotIn('[176]',self.store.route.read_text())
        with self.assertRaises(ValueError):self.store.publish(self.app,strict=True)
    def test_broken_preferences_and_bad_ids_are_not_overwritten(self):
        for value in (True,999,'../other'):
            with self.assertRaises(ValueError):self.store.save('native:192','Native',value)
        self.store.path.parent.mkdir(parents=True,exist_ok=True);self.store.path.write_bytes(b'broken')
        with self.assertRaises(ValueError):self.store.save('native:192','Native',0)
        self.assertEqual(self.store.path.read_bytes(),b'broken')
    def test_repeated_runtime_poll_avoids_rebuilding_unchanged_routes(self):
        self.store.save('custom:ground a','Ground A',0);publish_for_app(self.app);stamp=self.store.route.stat().st_mtime_ns
        publish_for_app(self.app);self.assertEqual(stamp,self.store.route.stat().st_mtime_ns)
        self.app.curstad='Ground B';publish_for_app(self.app);self.assertNotIn('[176]',self.store.route.read_text())
    def selector(self):
        return SimpleNamespace(app=self.app,render=Mock(),show_menu=Mock(),close=Mock(),context=(1,'1043','1629'),_context=lambda:(1,'1043','1629'),controller_connected=False,font=lambda z,bold=False:ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf' if bold else 'C:/Windows/Fonts/bahnschrift.ttf',z*2))
    def test_details_submenus_return_to_same_parent_without_saving_on_back(self):
        selector=self.selector();details=StadiumDetailsPanel(selector);details.activate(0);pitch=selector.prematch_panel
        self.assertIsInstance(pitch,PitchSettingsPanel);pitch.cycle(0,1);pitch.activate(4)
        self.assertIs(selector.prematch_panel,details);self.assertFalse(self.store.path.exists())
        details.activate(1);nets=selector.prematch_panel;self.assertIsInstance(nets,NetSettingsPanel);nets.handle(7,0);self.assertIs(selector.prematch_panel,details)
    def test_pitch_save_rejects_expired_match_or_stadium_context(self):
        panel=PitchSettingsPanel(self.selector());panel.choice.pitch=0;self.app.curstad='Changed';panel.activate(5)
        self.assertFalse(self.store.path.exists());self.assertIn('mudou',panel.message)
    def test_gallery_mouse_wheel_reaches_last_available_style(self):
        for i in range(1,16):shutil.copy2(self.source,self.source.with_name(f'pitchmowpattern_{i}_textures.rx3'))
        panel=PitchSettingsPanel(self.selector());panel.activate(0)
        for _ in range(10):panel.picker.handle(14,0)
        self.assertEqual(panel.picker.index,16);panel.picker.handle(6,0);self.assertEqual(panel.choice.pitch,15)
    def test_render_is_a_green_field_and_cache_refreshes_after_source_change(self):
        path=render_preview(self.root,self.source);before=path.stat().st_mtime_ns
        with Image.open(path) as image:
            self.assertEqual(image.size,(640,360));r,g,b=image.getpixel((320,200));self.assertGreater(g,r);self.assertGreater(g,b)
        self.assertEqual(render_preview(self.root,self.source),path);self.assertEqual(path.stat().st_mtime_ns,before)
        data=bytearray(self.source.read_bytes());data[-1]^=1;self.source.write_bytes(data)
        self.assertNotEqual(preview_path(self.root,self.source),path)
    def test_main_menu_groups_stadium_appearance(self):
        panel=PrematchPanel.__new__(PrematchPanel);self.assertEqual(panel.cards()[1][2],('Detalhes do','estádio'))
    def test_details_pitch_and_gallery_render_with_the_actual_overlay_api(self):
        render_preview(self.root,self.source);selector=self.selector()
        self.assertEqual(StadiumDetailsPanel(selector).render().size,(1200,920))
        panel=PitchSettingsPanel(selector);panel.choice.pitch=0;self.assertEqual(panel.render().size,(1200,1544))
        panel.activate(0);self.assertEqual(panel.render().size,(1200,1544))

try:
    from lupa import LuaRuntime
except ImportError:LuaRuntime=None
@unittest.skipIf(LuaRuntime is None,'lupa required')
class PitchLuaTests(unittest.TestCase):
    def lua(self,route):
        lua=LuaRuntime();lua.globals().ROUTE=route
        lua.execute('db={stadium={[0]={stadiumID=176,homeKitTeamID=1043,awayKitTeamID=1629}}};gSportsRNA={};function gSportsRNA:LoadScriptAsync(path) if path=="data/fifarna/lua/assets/server16_pitch.lua" then load(ROUTE)() end return 1 end;function gSportsRNA:LoadScriptAsyncComplete(job) end;function gSportsRNA:GetTable(name,idx) return {stadID=176,homeKitTeamID=1043,awayKitTeamID=1629} end;function gSportsRNA:GetInt(t,key) return t[key] end')
        lua.execute(LUA);return lua
    def test_matching_fixture_uses_selected_mow_and_all_other_fixtures_keep_fallback(self):
        lua=self.lua('Server16PitchProfiles={[176]={home=1043,away=1629,path="custom.rx3"}}')
        self.assertEqual(lua.globals().Server16PitchMow(0),'custom.rx3;');self.assertTrue(lua.globals().Server16PitchSelected())
        lua.execute('db.stadium[0].awayKitTeamID=383');self.assertEqual(lua.globals().Server16PitchMow(0),'')
        lua.globals().ROUTE='Server16PitchProfiles={}';self.assertFalse(lua.globals().Server16PitchSelected())
    def test_failed_or_missing_route_cannot_reuse_previous_style(self):
        lua=self.lua('Server16PitchProfiles={[176]={path="custom.rx3"}}');self.assertEqual(lua.globals().Server16PitchMow(0),'custom.rx3;')
        lua.execute('function gSportsRNA:LoadScriptAsync(path) error("missing") end')
        self.assertEqual(lua.globals().Server16PitchMow(0),'');self.assertFalse(lua.globals().Server16PitchSelected())
    def test_installer_preserves_existing_lua_and_dynamic_default_material(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'data/fifarna/lua/assets/stadium.lua';target.parent.mkdir(parents=True)
            original=(GAME/'data/fifarna/lua/assets/stadium.lua').read_text(encoding='utf-8-sig');target.write_text(original,encoding='utf8')
            install_routing(root);before=target.read_bytes();install_routing(root);self.assertEqual(before,target.read_bytes())
            body=target.read_text();self.lua('Server16PitchProfiles={}').execute(body)
            self.assertIn('dynamicmowpattern_${db.stadium[?].stadiumType}',body);self.assertIn('or Server16PitchSelected()',body)
            self.assertIn('${Server16PitchMow(?)}data/sceneassets/pitch/pitchmowpattern_',body)

if __name__=='__main__':unittest.main()
