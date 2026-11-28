import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from server16_py.net_customization import NetProfiles, NetChoice, scope_for_app, install_routing, LUA
from server16_py.net_settings_panel import NetSettingsPanel
from server16_py.prematch_panel import PrematchPanel

class NetCustomizationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        for index in (0,1,9,13):
            path=self.root/f'FSW/Nets/netcolor_{index}_textures.rx3';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'RX3l'+bytes(60))
            dest=self.root/f'data/sceneassets/server16_nets/{path.name}';dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(path.read_bytes())
        self.store=NetProfiles(self.root)
        self.app=SimpleNamespace(exedir=self.root,STADID='176',injID='176',curstad='BRA - Maracanã',HID='1043',AID='1629',module_enabled=lambda name:True,log=Mock())
    def test_native_and_custom_stadium_identity_never_uses_home_team_as_key(self):
        key,title,slot=scope_for_app(self.app);self.assertEqual(slot,176);self.assertEqual(key,'custom:bra - maracanã')
        self.app.HID='999';self.assertEqual(scope_for_app(self.app),(key,title,slot))
        self.app.curstad='';self.app.STADID='192';self.assertEqual(scope_for_app(self.app)[0],'native:192')
    def test_ambiguous_injection_slot_is_not_saved_as_a_native_ground(self):
        self.app.curstad=''
        with self.assertRaises(ValueError):scope_for_app(self.app)
        self.app._stadium_assets_native=True;self.assertEqual(scope_for_app(self.app)[0],'native:176')
    def test_reused_slot_does_not_inherit_another_custom_stadium(self):
        key,title,_=scope_for_app(self.app);choice=NetChoice(1,1,13);self.store.save(key,title,choice);self.store.publish(self.app)
        text=self.store.route.read_text();self.assertIn('[176]',text);self.assertIn('home=1043, away=1629',text)
        self.app.curstad='Other ground';self.store.publish(self.app);self.assertNotIn('[176]',self.store.route.read_text())
        self.app.curstad=title;self.app.STADID='261';self.app.injID='261';self.store.publish(self.app)
        self.assertIn('[261]',self.store.route.read_text());self.assertNotIn('[176]',self.store.route.read_text())
    def test_restoring_default_preserves_other_stadium_choices(self):
        self.store.save('native:192','Maracanã',NetChoice(1,None,13));self.store.save('native:32','Other',NetChoice(0,1,9))
        self.store.save('native:192','Maracanã',NetChoice());self.assertNotIn('native:192',self.store.load()['stadiums'])
        self.assertEqual(self.store.choice('native:32'),NetChoice(0,1,9))
    def test_module_off_publishes_no_overrides_but_keeps_preferences(self):
        key,title,_=scope_for_app(self.app);self.store.save(key,title,NetChoice(1,1,13));before=self.store.path.read_bytes()
        self.app.module_enabled=lambda name:False;self.store.publish(self.app)
        self.assertNotIn('[176]',self.store.route.read_text());self.assertEqual(self.store.path.read_bytes(),before)
    def test_invalid_or_missing_color_cannot_overwrite_saved_profile(self):
        self.store.save('native:192','Ground',NetChoice(0,None,0));before=self.store.path.read_bytes()
        for choice in (NetChoice(8,None,0),NetChoice(1,None,999),NetChoice(True,None,0)):
            with self.assertRaises(ValueError):self.store.save('native:192','Ground',choice)
            self.assertEqual(self.store.path.read_bytes(),before)
    def test_corrupt_preferences_are_not_replaced(self):
        self.store.path.parent.mkdir(parents=True);self.store.path.write_bytes(b'broken')
        with self.assertRaises(ValueError):self.store.save('native:192','Ground',NetChoice())
        self.assertEqual(self.store.path.read_bytes(),b'broken')
    def selector(self):
        return SimpleNamespace(app=self.app,context=(1,'1043','1629'),_context=lambda:(1,'1043','1629'),render=Mock(),show_menu=Mock(),close=Mock())
    def test_preview_and_back_do_not_apply_and_changed_stadium_rejects_save(self):
        selector=self.selector();panel=NetSettingsPanel(selector);panel.cycle(0,1);panel.activate(4)
        self.assertFalse(self.store.path.exists());selector.show_menu.assert_called_once()
        self.app.curstad='Changed';panel.activate(5);self.assertFalse(self.store.path.exists());self.assertIn('mudou',panel.message)
    def test_menu_keeps_stadium_and_nets_side_by_side(self):
        panel=PrematchPanel.__new__(PrematchPanel);cards=panel.cards();self.assertEqual([r[0] for r in cards[:2]],[1,7])
        self.assertEqual(cards[0][1][1],cards[1][1][1])
    def test_controller_focus_follows_button_positions_and_arrows_change_only_the_option(self):
        panel=NetSettingsPanel(self.selector());panel.focus=5;panel.handle(4,0);self.assertEqual(panel.focus,3)
        panel.focus=0;panel.handle(3,0);self.assertEqual(panel.choice.pattern,0);self.assertEqual(panel.focus,0)
        panel.handle(5,0);self.assertEqual(panel.focus,1)

try:
    from lupa import LuaRuntime
except ImportError:LuaRuntime=None

@unittest.skipIf(LuaRuntime is None,'Install lupa to execute actual FIFA Lua callbacks')
class GoalNetLuaTests(unittest.TestCase):
    def lua(self, route):
        lua=LuaRuntime();lua.execute('db={goalnet={[2]={stadiumID=176}},stadium={[1]={homeKitTeamID=1043,awayKitTeamID=1629}}};gSportsRNA={}');lua.globals().ROUTE=route
        lua.execute('function gSportsRNA:LoadScriptAsync(path) assert(path=="data/fifarna/lua/assets/server16_nets.lua");load(ROUTE)();return 1 end; function gSportsRNA:LoadScriptAsyncComplete(job) end')
        lua.execute(LUA);return lua
    def test_actual_lua_dispatch_applies_both_sides_only_for_the_matching_fixture(self):
        lua=self.lua('Server16NetProfiles={[176]={home=1043,away=1629,mesh="square.rx3",mesh_id=0,color="red.rx3",color_id=13,goal="frame.rx3",goal_id=1,texture="frame_tex.rx3"}}')
        lua.globals().Server16NetUpdate(2);self.assertEqual(lua.globals().Server16NetMesh(2),'square.rx3;')
        self.assertEqual(lua.globals().Server16NetColor(2),'red.rx3;');self.assertEqual(lua.globals().Server16GoalModel(2),'frame.rx3;')
        self.assertEqual(lua.eval('db.goalnet[2].netID'),0);self.assertEqual(lua.eval('db.goalnet[2].netColorID'),13);self.assertEqual(lua.eval('db.goalnet[2].goalType'),1)
        lua.execute('db.stadium[1].awayKitTeamID=3');lua.globals().Server16NetUpdate(2);self.assertEqual(lua.globals().Server16NetMesh(2),'')
    def test_missing_route_or_load_failure_cannot_reuse_previous_match(self):
        lua=self.lua('Server16NetProfiles={[176]={mesh="square.rx3"}}');lua.globals().Server16NetUpdate(2)
        self.assertEqual(lua.globals().Server16NetMesh(2),'square.rx3;')
        lua.globals().ROUTE='Server16NetProfiles={}';lua.globals().Server16NetUpdate(2);self.assertEqual(lua.globals().Server16NetMesh(2),'')
        lua.execute('function gSportsRNA:LoadScriptAsync(path) error("missing") end');lua.globals().Server16NetUpdate(2);self.assertEqual(lua.globals().Server16NetColor(2),'')
    def test_installed_goalnet_lua_remains_valid_and_keeps_original_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'data/fifarna/lua/assets/goalnet.lua';path.parent.mkdir(parents=True)
            # A small real-format original; loading/asset lookup are game-owned.
            original='function GoalNetUpdate(idx)\n local net = db.goalnet[idx]\nend\nfunction GoalNetAssetBind(goalnet)\n local a="${GetRMNetShape(?)}"\n local b="${GetRMNetColour(?)}"\n local c="${GetRMGoalPost(?)}"\n local d="${GetRMGoalPostTex(?)}"\n local e="${GetRMSupportPost(?)}"\nend\n'
            path.write_text(original);install_routing(root);first=path.read_bytes();install_routing(root);self.assertEqual(path.read_bytes(),first)
            lua=self.lua('Server16NetProfiles={}');lua.execute(path.read_text());lua.globals().GoalNetUpdate(2)
            self.assertEqual(lua.globals().Server16NetMesh(2),'');self.assertIn('${GetRMNetShape(?)}',path.read_text())

if __name__=='__main__':unittest.main()
