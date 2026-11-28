import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_frontend_server_update import replace_functions


class FrozenFunctionUpdateTests(unittest.TestCase):
    def test_only_requested_method_changes(self):
        old=compile('version=1\nclass App:\n def changed(self):return "old"\n def kept(self):return "keep"\n','old.py','exec')
        new=compile('version=2\nclass App:\n def changed(self):return "new"\n def kept(self):return "wrong"\n','old.py','exec')
        scope={};exec(replace_functions(old,new,['App.changed']),scope)
        self.assertEqual(scope['version'],1)
        self.assertEqual(scope['App']().changed(),'new')
        self.assertEqual(scope['App']().kept(),'keep')

    def test_missing_target_is_rejected(self):
        code=compile('class App:\n def present(self):pass\n','module.py','exec')
        with self.assertRaises(ValueError):replace_functions(code,code,['App.missing'])


if __name__=='__main__':unittest.main()
