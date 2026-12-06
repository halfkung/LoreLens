import tempfile
import unittest
from pathlib import Path
from lorelens.core import Journal, payload, load_profile, LocalClient, BASE

class TestCore(unittest.TestCase):
    def test_text_payload(self):
        p=payload('gemma3:4b',load_profile(),text='We must return.')
        self.assertFalse(p['stream']); self.assertIn('We must return.',p['messages'][1]['content']); self.assertNotIn('images',p['messages'][1])
    def test_vision_payload(self):
        p=payload('gemma3:4b',load_profile(),image=b'abc'); self.assertEqual(p['messages'][1]['images'],['YWJj'])
    def test_empty(self):
        with self.assertRaises(ValueError): payload('gemma3:4b',load_profile())
    def test_cloud_rejected(self):
        with self.assertRaises(ValueError): payload('gemma3:4b-cloud',load_profile(),text='hi')
    def test_local_endpoint(self): self.assertEqual(BASE,'http://127.0.0.1:11434')
    def test_memory_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(Path(d)/'j.db'); j.add('a','one','hello','สวัสดี',True); j.add('a','two','other','อื่น'); j.add('b','one','different','ต่าง')
            self.assertEqual(len(j.recent('a','one')),1); self.assertTrue(j.recent('a','one')[0]['user_verified']); j.clear('a','one'); self.assertEqual(j.recent('a','one'),[]); self.assertEqual(len(j.recent('a','two')),1)
if __name__=='__main__': unittest.main()
