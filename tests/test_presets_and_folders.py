import tempfile, unittest
from pathlib import Path
import numpy as np
from motion import apply_detection_preset, normalize_detection_settings, DETECTION_PRESETS, TUNING_KEYS, moving_kinds
from stream import assign_capture_folder, legacy_capture_folder, safe_folder_name

class PresetTests(unittest.TestCase):
    def test_migration_applies_selected_mode_and_preserves_other_settings(self):
        c={'detection_mode':'vehicles','sensitivity':10,'zone':[[0,0]],'volume':40,'capture_video':True}
        normalize_detection_settings(c)
        self.assertTrue(c['tuning_locked']); self.assertEqual(tuple(c[k] for k in TUNING_KEYS),DETECTION_PRESETS['vehicles'])
        self.assertEqual((c['zone'],c['volume'],c['capture_video']),([[0,0]],40,True))
    def test_all_modes_and_custom_persistence(self):
        c={}
        for mode,preset in DETECTION_PRESETS.items():
            apply_detection_preset(c,mode); self.assertEqual(tuple(c[k] for k in TUNING_KEYS),preset)
        c.update(tuning_locked=False,sensitivity=19); normalize_detection_settings(c); self.assertEqual(c['sensitivity'],19)
        apply_detection_preset(c); self.assertEqual(c['sensitivity'],65); self.assertTrue(c['tuning_locked'])
    def test_pedestrian_motion_over_parked_car(self):
        zone=np.full((100,100),255,np.uint8); changed=np.zeros_like(zone); changed[30:70,35:45]=255
        boxes=[(.35,.3,.45,.7,0),(.1,.2,.9,.8,2)]
        self.assertEqual(moving_kinds(boxes,changed,zone),{'person'})
        changed[30:70,60:80]=255
        self.assertEqual(moving_kinds(boxes,changed,zone),{'person','vehicle'})

class FolderTests(unittest.TestCase):
    def test_migrate_rename_restart_case_only(self):
        with tempfile.TemporaryDirectory() as td:
            c={'id':'gate-id','name':'Gate'}; old=legacy_capture_folder(td,c['id']); old.mkdir(); (old/'photo.jpg').write_bytes(b'abc')
            gate=assign_capture_folder(td,c); self.assertEqual(gate.name,'Gate'); self.assertFalse(old.exists()); self.assertEqual((gate/'Snapshot'/'photo.jpg').read_bytes(),b'abc')
            c['name']='Gate 1'; renamed=assign_capture_folder(td,c); self.assertEqual(renamed.name,'Gate 1'); self.assertFalse(gate.exists()); self.assertEqual(assign_capture_folder(td,c),renamed)
            c['name']='gate 1'; new=assign_capture_folder(td,c); self.assertEqual(new.name,'gate 1'); self.assertEqual((new/'Snapshot'/'photo.jpg').read_bytes(),b'abc')
    def test_duplicate_names_and_unrelated_data(self):
        with tempfile.TemporaryDirectory() as td:
            a={'id':'a','name':'Gate'}; b={'id':'b','name':'Gate'}; pa=assign_capture_folder(td,a); pb=assign_capture_folder(td,b); self.assertEqual(pb.name,'Gate (2)'); (pa/'a.jpg').touch(); (pb/'b.jpg').touch(); self.assertEqual(assign_capture_folder(td,b),pb)
            b['name']='Dock'; pd=assign_capture_folder(td,b); self.assertEqual(pd.name,'Dock'); self.assertTrue((pd/'Snapshot'/'b.jpg').exists()); self.assertTrue((pa/'a.jpg').exists()); self.assertFalse((pd/'Snapshot'/'a.jpg').exists())
    def test_windows_safe_names(self):
        for name in ('..','../a','CON','LPT1.txt','A/B','Gate:1','   '):
            safe=safe_folder_name(name); self.assertNotIn('/',safe); self.assertNotIn(':',safe); self.assertNotIn(safe,('..','CON','LPT1.txt',''))

    def test_sort_existing_named_folder_collisions_and_rename(self):
        with tempfile.TemporaryDirectory() as td:
            c={'id':'gate','name':'Gate'}; folder=assign_capture_folder(td,c)
            self.assertTrue((folder/'Snapshot').is_dir()); self.assertTrue((folder/'Video').is_dir())
            (folder/'Snapshot'/'event.JPG').write_bytes(b'original')
            (folder/'event.jpg').write_bytes(b'new'); (folder/'event.mp4').write_bytes(b'clip')
            (folder/'unrelated.txt').write_bytes(b'other'); (folder/'bad.part.mp4').touch()
            assign_capture_folder(td,c)
            self.assertEqual((folder/'Snapshot'/'event.JPG').read_bytes(),b'original')
            self.assertEqual((folder/'Snapshot'/'event (2).jpg').read_bytes(),b'new')
            self.assertEqual((folder/'Video'/'event.mp4').read_bytes(),b'clip')
            self.assertFalse((folder/'event.jpg').exists()); self.assertFalse((folder/'event.mp4').exists())
            self.assertTrue((folder/'unrelated.txt').exists()); self.assertTrue((folder/'bad.part.mp4').exists())
            self.assertEqual(assign_capture_folder(td,c),folder)
            c['name']='Gate 1'; new=assign_capture_folder(td,c)
            self.assertFalse(folder.exists()); self.assertEqual((new/'Video'/'event.mp4').read_bytes(),b'clip')
            self.assertEqual((new/'Snapshot'/'event (2).jpg').read_bytes(),b'new')
