import hashlib, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import updates

class InstallerUpdates(unittest.TestCase):
    @unittest.skipUnless(sys.platform=='win32','requires Windows mutexes')
    def test_detects_active_installer_until_mutex_closes(self):
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.CreateMutexW.argtypes=(wintypes.LPVOID,wintypes.BOOL,wintypes.LPCWSTR)
        kernel.CreateMutexW.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=(wintypes.HANDLE,)
        kernel.CloseHandle.restype=wintypes.BOOL
        with patch.object(updates,'INSTALLER_MUTEX',updates.INSTALLER_MUTEX+'.test'):
            self.assertFalse(updates.installer_is_running())
            handle=kernel.CreateMutexW(None,False,updates.INSTALLER_MUTEX)
            self.assertTrue(handle)
            try:
                self.assertTrue(updates.installer_is_running())
            finally:
                kernel.CloseHandle(handle)
            self.assertFalse(updates.installer_is_running())

    def test_assets_by_installation_type(self):
        digest='sha256:'+'0'*64
        url='https://github.com/jimhatesyou/MotionPing/releases/download/v1.0.1/'
        release={'tag_name':'v1.0.1','assets':[{'name':name,'digest':digest,'browser_download_url':url+name} for name in ('MotionPing.zip','MotionPing_Setup_v1.0.1.exe')]}
        with patch.object(updates,'VERSION','1.0.0'), patch.object(updates,'fetch',return_value=json.dumps(release).encode()):
            with patch.object(sys,'frozen',False,create=True): self.assertTrue(updates.check()[1].endswith('MotionPing.zip'))
            with patch.object(sys,'frozen',True,create=True): self.assertTrue(updates.check()[1].endswith('MotionPing_Setup_v1.0.1.exe'))
    def test_official_update_source_only(self):
        release={'tag_name':'v9.0.0','assets':[{'name':'MotionPing.zip','digest':'sha256:'+'0'*64,'browser_download_url':'https://github.com/other/project/releases/download/v9.0.0/MotionPing.zip'}]}
        with patch.object(updates,'fetch',return_value=json.dumps(release).encode()) as fetch:
            with patch.object(sys,'frozen',False,create=True):
                with self.assertRaisesRegex(ValueError,'Unexpected asset URL'): updates.check()
            fetch.assert_called_once_with('https://api.github.com/repos/jimhatesyou/MotionPing/releases/latest',2*1024*1024)
        with self.assertRaises(TypeError): updates.check('other/project')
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
    def test_progress_reports_real_bytes_and_verification(self):
        raw=b'MZ'+b'x'*(2*1048576)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'update'; root.mkdir()
            response=io.BytesIO(raw); response.headers={'Content-Length':str(len(raw))}
            events=[]
            with patch.object(updates.tempfile,'mkdtemp',return_value=str(root)),patch.object(updates.urllib.request,'urlopen',return_value=response):
                updates.prepare_installer('v1.0.7','https://example.com/test',hashlib.sha256(raw).hexdigest(),events.append)
            transfers=[e for e in events if e[0]=='download']
            self.assertEqual([e[2] for e in transfers],[0,1048576,2097152,len(raw)])
            self.assertTrue(all(e[3]==len(raw) for e in transfers))
            self.assertEqual(events[-1][0],'ready')
            self.assertTrue(any('checksum verified' in e[1] for e in events))
    def test_incomplete_download_never_reports_ready(self):
        raw=b'MZpartial'
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'update'; root.mkdir()
            response=io.BytesIO(raw); response.headers={'Content-Length':str(len(raw)+1)}
            events=[]
            with patch.object(updates.tempfile,'mkdtemp',return_value=str(root)),patch.object(updates.urllib.request,'urlopen',return_value=response):
                with self.assertRaisesRegex(ValueError,'Incomplete'):
                    updates.prepare_installer('v1.0.7','https://example.com/test',hashlib.sha256(raw).hexdigest(),events.append)
            self.assertFalse(root.exists())
            self.assertFalse(any(e[0]=='ready' for e in events))
    def test_installer_restart_uses_fresh_bootloader_environment(self):
        import ctypes
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); exe=root/'MotionPing_Setup_v9.0.0.exe'; exe.touch()
            kernel=Mock()
            with patch.object(ctypes,'windll',Mock(kernel32=kernel),create=True),patch.object(sys,'_MEIPASS',str(root),create=True),patch.object(updates.subprocess,'Popen') as launch:
                updates.launch_installer(root,root/'update.log')
            args=launch.call_args.args[0]
            self.assertIn('/SILENT',args)
            self.assertIn('/MOTIONPINGUPDATEPID='+str(updates.os.getpid()),args)
            self.assertEqual(launch.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'],'1')
            self.assertEqual(launch.call_args.kwargs['cwd'],root)
            self.assertEqual(kernel.SetDllDirectoryW.call_args_list[0].args,(None,))
    def test_reject_non_exe(self):
        raw=b'not exe'
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'update'; root.mkdir()
            with patch.object(updates.tempfile,'mkdtemp',return_value=str(root)),patch.object(updates.urllib.request,'urlopen',return_value=io.BytesIO(raw)):
                with self.assertRaisesRegex(ValueError,'Windows executable'): updates.prepare_installer('v1.0.1','https://example.com/test',hashlib.sha256(raw).hexdigest())
if __name__=='__main__': unittest.main()
