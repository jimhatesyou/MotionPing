import hashlib, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import updates

class InstallerUpdates(unittest.TestCase):
    def test_assets_by_installation_type(self):
        digest='sha256:'+'0'*64
        url='https://github.com/jimhatesyou/MotionPing/releases/download/v1.0.1/'
        release={'tag_name':'v1.0.1','assets':[{'name':name,'digest':digest,'browser_download_url':url+name} for name in ('MotionPing.zip','MotionPing_Setup_v1.0.1.exe')]}
        with patch.object(updates,'VERSION','1.0.0'), patch.object(updates,'fetch',return_value=json.dumps(release).encode()):
            with patch.object(sys,'frozen',False,create=True): self.assertTrue(updates.check('jimhatesyou/MotionPing')[1].endswith('MotionPing.zip'))
            with patch.object(sys,'frozen',True,create=True): self.assertTrue(updates.check('jimhatesyou/MotionPing')[1].endswith('MotionPing_Setup_v1.0.1.exe'))
    def test_installer_checksum_and_header(self):
        raw=b'MZ'+b'sample installer'
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'update'; root.mkdir()
            with patch.object(updates.tempfile,'mkdtemp',return_value=str(root)),patch.object(updates.urllib.request,'urlopen',return_value=io.BytesIO(raw)):
                out=updates.prepare_installer('v1.0.1','https://example.com/test',hashlib.sha256(raw).hexdigest())
                self.assertEqual((out/'MotionPing_Setup_v1.0.1.exe').read_bytes(),raw)
            with patch.object(updates.tempfile,'mkdtemp',return_value=str(root)),patch.object(updates.urllib.request,'urlopen',return_value=io.BytesIO(raw)):
                with self.assertRaisesRegex(ValueError,'checksum'): updates.prepare_installer('v1.0.1','https://example.com/test','0'*64)
                self.assertFalse(root.exists())
    def test_reject_non_exe(self):
        raw=b'not exe'
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'update'; root.mkdir()
            with patch.object(updates.tempfile,'mkdtemp',return_value=str(root)),patch.object(updates.urllib.request,'urlopen',return_value=io.BytesIO(raw)):
                with self.assertRaisesRegex(ValueError,'Windows executable'): updates.prepare_installer('v1.0.1','https://example.com/test',hashlib.sha256(raw).hexdigest())
if __name__=='__main__': unittest.main()
