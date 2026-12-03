import csv
import tempfile
import json
import math
from unittest.mock import patch
import unittest
from pathlib import Path
from core import Monitor, parse_packet
from model import examples, event_metrics

class MonitorTests(unittest.TestCase):
    def test_protocol(self):
        self.assertEqual(parse_packet('5000,1998,24.02,50.85,1,0'),(5000,(1998.,24.02,50.85),0))
        self.assertEqual(parse_packet('10000,,,,0,-100'),(10000,None,-100))
        for bad in ['hello','1,nan,22,50,1,0','1,0,22,50,1,0','1,800,22,150,1,0']:
            with self.assertRaises(ValueError):parse_packet(bad)

    def test_timed_alert_and_reset(self):
        m=Monitor()
        for t in range(0,85,5):m.accept(t,(1300,23,45))
        self.assertFalse(m.vent) # six-sample mean first ready at t=25
        m.accept(85,(1300,23,45));self.assertTrue(m.vent)
        for t in range(90,165,5):m.accept(t,(650,23,45))
        self.assertTrue(m.vent)
        m.accept(165,(650,23,45));self.assertFalse(m.vent)

    def test_missing_resets_window_and_timer(self):
        m=Monitor()
        for t in range(0,80,5):m.accept(t,(1300,23,45))
        m.invalidate();self.assertEqual(m.status,'OUTDATED');self.assertIsNone(m.high_since)
        m.invalidate();self.assertEqual(m.status,'UNAVAILABLE')
        for t in range(90,120,5):m.accept(t,(1300,23,45))
        self.assertFalse(m.vent);self.assertEqual(m.high_since,115)

    def test_hysteresis_comfort_and_gap(self):
        m=Monitor();m.vent=True
        for t in range(0,100,5):m.accept(t,(950,28,65))
        self.assertTrue(m.vent);self.assertEqual(m.comfort,(True,True))
        m.accept(120,(950,23,45));self.assertIsNone(m.mean)

    def test_feature_windows(self):
        m=Monitor()
        for t in range(0,325,5):m.accept(t,(600+t,23,45))
        self.assertIsNone(m.features())
        m.accept(325,(925,23,45))
        f=m.features();self.assertEqual(len(f),5);self.assertAlmostEqual(f[-1],60)
        m.invalidate();self.assertIsNone(m.features())

    def test_training_targets_and_session_boundary(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'data.csv'
            with path.open('w',newline='') as f:
                w=csv.writer(f);w.writerow(['elapsed_s','co2_ppm','temp_c','rh_pct','valid'])
                for i in range(150):w.writerow([i*5,600+i,23,45,1])
            x,y,times,current,_=examples(path)
            self.assertEqual(len(x),25)
            self.assertEqual(y[0],725);self.assertEqual(current[0],665);self.assertEqual(times[0],325)
            self.assertLessEqual(max(times)+300,745)

    def test_event_metrics_counts_misses_and_false_episodes(self):
        rows=[(t,None,1200 if 400<=t<=470 or 700<=t<=770 else 700) for t in range(0,900,5)]
        metrics=event_metrics(rows,[0,5,200,205,300,305],[1200]*6,[700]*6)
        self.assertEqual(metrics['events'],2)
        self.assertEqual(metrics['true_warnings'],1)
        self.assertEqual(metrics['missed_events'],1)
        self.assertEqual(metrics['false_warnings'],1)

    def test_full_training_pipeline_and_guard(self):
        import model
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.object(model,'ROOT',root):
                with self.assertRaises(ValueError):model.train_and_evaluate()
                for session in range(6):
                    folder=root/'data'/str(session);folder.mkdir(parents=True)
                    (folder/'session.json').write_text(json.dumps(dict(kind='study',completed=True,duration_s=2700,started_at=str(session))))
                    with (folder/'readings.csv').open('w',newline='') as f:
                        w=csv.writer(f);w.writerow(['elapsed_s','co2_ppm','temp_c','rh_pct','valid'])
                        for i in range(541):w.writerow([i*5,900+300*math.sin(i/80+session),23,45,1])
                report=model.train_and_evaluate()
                self.assertEqual(report['training_sessions'],['0','1','2','3'])
                self.assertEqual(report['test_sessions'],['4','5'])
                self.assertTrue(math.isfinite(report['model_rmse_ppm']))
                self.assertTrue((root/'reports'/'test_predictions.csv').exists())
                self.assertTrue((root/'model.json').exists())

if __name__=='__main__':unittest.main()
