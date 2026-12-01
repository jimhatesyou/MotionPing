import unittest
from motion import ConnectionStats, today_count, record_today, format_elapsed

class Status(unittest.TestCase):
    def test_daily_counts_and_rollover(self):
        c={}
        record_today(c,'2026-12-01'); record_today(c,'2026-12-01')
        self.assertEqual(today_count(dict(c),'2026-12-01'),2)
        self.assertEqual(today_count(c,'2026-12-02'),0)
        record_today(c,'2026-12-02'); self.assertEqual(today_count(c,'2026-12-02'),1)
    def test_stability_and_interruptions(self):
        s=ConnectionStats(); s.observe(0,True,False); self.assertIsNone(s.stability)
        s.observe(1,True,True); s.observe(4,True,False); s.observe(5,True,True); s.observe(6,True,True)
        self.assertAlmostEqual(s.stability,100*4/6); self.assertEqual(s.drops,1); self.assertEqual(s.connected_for(6),1)
    def test_disabled_and_unobserved(self):
        s=ConnectionStats(); s.observe(0,True,True); s.observe(2,False,False); s.observe(4,False,False); s.observe(6,True,True); s.observe(100,True,True)
        self.assertEqual(s.total,2); self.assertEqual(s.stability,100); self.assertEqual(s.drops,0); self.assertEqual(s.connected_for(100),0)
    def test_elapsed(self):
        self.assertEqual(format_elapsed(3665),'1h 01m'); self.assertEqual(format_elapsed(65),'1m 05s')
