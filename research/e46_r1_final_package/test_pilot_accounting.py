import unittest
from pilot_accounting import account

def row(i,t,lat=500,status=200,error='',cens='',end=None):
    return dict(request_id=str(i),t_start=t,t_end=t+lat/1000 if end is None else end,latency_ms=lat,status=status,error=error,censored_at=cens)
class Pilot(unittest.TestCase):
    def test_half_open(self):
        r=account([row(1,240),row(2,300,501),row(3,420),row(4,899),row(5,900)],0)['windows'];self.assertEqual([r[k]['starts'] for k in ('pre','transition','post_fixed','post_all')],[1,1,2,3]);self.assertEqual(r['post_all']['late'],1)
    def test_late_and_error_union(self):
        r=account([row(1,301,501,500)],0)['windows']['post_all'];self.assertEqual((r['late'],r['errors'],r['known_late_or_error']),(1,1,1))
    def test_censor(self):
        r=account([row(1,430,cens='true',end='')],0)['windows']['post_fixed'];self.assertEqual(r['unknown_combined_outcome'],1)
    def test_after_measurement_before_drain(self):
        r=account([row(1,899,2000)],0)['windows']['post_fixed'];self.assertEqual(r['late'],1)
    def test_after_drain_rejected(self):
        with self.assertRaisesRegex(ValueError,'outside drain'):account([row(1,899,122000)],0)
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):account([row(1,100),row(1,301)],0)
    def test_no_data(self):
        with self.assertRaises(ValueError):account([],0)
    def test_empty_window(self):
        r=account([row(1,301)],0)['windows']['pre'];self.assertIsNone(r['latency_violation_fraction_resolved'])
    def test_epoch(self):
        r=account([row(1,1000300)],1000000)['windows']['transition'];self.assertEqual(r['starts'],1)
if __name__=='__main__':unittest.main()
