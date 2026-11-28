import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from server16_py.narration_runtime import NarrationRuntime, narration_runtime
from server16_py.prematch_panel import PrematchPanel


class NarrationEditionTests(unittest.TestCase):
    def test_public_menu_has_no_narrator_card_but_keeps_other_actions(self):
        panel=PrematchPanel.__new__(PrematchPanel)
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',False):
            actions={action for action,_,_ in panel.cards()}
        self.assertNotIn(3,actions)
        self.assertTrue({0,1,2,6}.issubset(actions))

    def test_full_edition_menu_keeps_narrator_card(self):
        panel=PrematchPanel.__new__(PrematchPanel)
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',True):
            self.assertIn(3,{action for action,_,_ in panel.cards()})

    def test_public_factory_does_not_create_a_runtime_or_change_preferences(self):
        app=SimpleNamespace()
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',False), \
             patch('server16_py.narration_runtime.mmap.mmap') as channel, \
             patch('server16_py.narration_runtime.narration_root') as folder:
            with self.assertRaisesRegex(RuntimeError,'narração original'):
                narration_runtime(app)
        channel.assert_not_called();folder.assert_not_called()
        self.assertFalse(hasattr(app,'_narration_runtime'))

    def test_public_direct_constructor_is_also_blocked(self):
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',False), \
             patch('server16_py.narration_runtime.mmap.mmap') as channel:
            with self.assertRaises(RuntimeError):NarrationRuntime(SimpleNamespace())
        channel.assert_not_called()

    def test_public_tick_does_not_emit_requests_or_notices(self):
        runtime=NarrationRuntime.__new__(NarrationRuntime)
        runtime.app=SimpleNamespace(show_narration_applied=Mock())
        runtime.shared=SimpleNamespace(command=7)
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',False):runtime.tick(True)
        self.assertEqual(runtime.shared.command,7)
        runtime.app.show_narration_applied.assert_not_called()

    def test_public_apply_is_blocked_before_touching_audio_channel(self):
        runtime=NarrationRuntime.__new__(NarrationRuntime)
        runtime.shared=SimpleNamespace(command=7)
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',False):
            with self.assertRaises(RuntimeError):runtime.apply('FIFA Friends IA')
        self.assertEqual(runtime.shared.command,7)

    def test_full_edition_reuses_the_runtime(self):
        existing=object();app=SimpleNamespace(_narration_runtime=existing)
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',True):
            self.assertIs(narration_runtime(app),existing)

    def test_full_edition_still_requests_the_selected_narrator(self):
        runtime=NarrationRuntime.__new__(NarrationRuntime)
        runtime.app=SimpleNamespace(show_narration_loading=Mock())
        runtime.shared=SimpleNamespace(phase=1,ready=1,command=0)
        runtime.pending=None
        runtime.profiles=lambda:[{'name':'Tiago Leifert','path':Path('original.npack')}]
        runtime._context=lambda:(1,2,3)
        runtime._stadium_package=lambda item:item['path']
        with patch('server16_py.NARRATION_PICKER_AVAILABLE',True):runtime.apply('Tiago Leifert')
        self.assertEqual(runtime.shared.command,1)
        self.assertEqual(runtime.pending,'Tiago Leifert')
        runtime.app.show_narration_loading.assert_called_once()


if __name__=='__main__':unittest.main()
