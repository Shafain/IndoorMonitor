import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from bridge import Bridge, make_handler
from conditions import assess

class ConditionsTests(unittest.TestCase):
    def test_all_inclusive_boundaries(self):
        for t in (20, 26):
            for h in (30, 60):
                self.assertEqual(assess((1000,t,h),True)['state'],'good')

    def test_each_out_of_range_is_bad_independently(self):
        for values in [(1001,23,45),(2286,23,45),(700,19.9,45),(700,26.1,45),(700,23,29.9),(700,23,60.1)]:
            result=assess(values,True)
            self.assertEqual(result['state'],'bad',values)
            self.assertEqual(len(result['actions']),1)

    def test_all_bad_returns_three_actions(self):
        self.assertEqual(len(assess((2000,28,70),True)['actions']),3)

    def test_invalid_and_stale_never_good(self):
        for value in [None,1,'abc',[],[1,2],(float('nan'),23,45),(700,float('inf'),45),(700,23,101),(0,23,45),(True,23,45)]:
            result=assess(value,True)
            self.assertEqual(result['state'],'unknown')
            self.assertTrue(all(m['value'] is None for m in result['metrics']))
        self.assertEqual(assess((700,23,45),False)['state'],'unknown')

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.bridge=Bridge(self.tmp.name)

    def test_freshness_disconnect_and_recovery(self):
        b=self.bridge; b.connected=True; b.sample(0,(700,23,45),now=100)
        self.assertEqual(b.snapshot(107)['assessment']['state'],'good')
        self.assertEqual(b.snapshot(107.01)['assessment']['state'],'unknown')
        b.connected=False
        self.assertEqual(b.snapshot(101)['assessment']['state'],'unknown')
        b.connected=True;b.sample(5000,None,now=105)
        self.assertEqual(b.snapshot(105)['assessment']['state'],'unknown')
        b.sample(10000,(2286,23,45),now=110)
        self.assertEqual(b.snapshot(110)['assessment']['state'],'bad')

    def test_sensor_recordings_persist(self):
        b=self.bridge
        meta=b.start_session('Test room','study')
        self.addCleanup(lambda: b.finish_session() if b.recording else None)
        self.assertEqual(meta['kind'],'study')
        b.sample(0,(700,23,45));b.sample(5000,None,'MISSING')
        finished=b.finish_session()
        self.assertTrue(finished['completed'])
        self.assertEqual(b.sessions()[0]['room'],'Test room')
        csv=b.session_csv(meta['id']).decode()
        self.assertIn('co2_ppm,temp_c,rh_pct,valid,error',csv)
        self.assertIn('700,23,45,1,0',csv)
        self.assertIn('0,MISSING',csv)
        self.assertEqual([r['humidity'] for r in b.session_readings(meta['id'])], [45, None])

    def test_recording_chart_preserves_gaps_and_legacy_columns(self):
        folder = Path(self.tmp.name) / 'data' / 'old_trial'
        folder.mkdir(parents=True)
        path = folder / 'readings.csv'
        path.write_text(
            'timestamp,elapsed_s,device_ms,co2_ppm,temp_c,rh_pct,valid,error,status,mean_co2\n'
            't,5.25,5000,1100,22.8,41,1,0,VALID,900\n'
            't,10,10000,,,,0,MISSING,OUTDATED,\n'
            't,15,15000,800,nan,39,1,0,VALID,\n'
            't,20,20000,820,21,43,1,0,VALID,921\n', encoding='utf-8')
        rows = self.bridge.session_readings('old_trial')
        self.assertEqual([row['time'] for row in rows], [5250, 10000, 15000, 20000])
        self.assertEqual([row['co2'] for row in rows], [1100, None, None, 820])
        self.assertEqual(rows[0]['temperature'], 22.8)
        self.assertEqual(rows[-1]['humidity'], 43)

    def test_duplicate_recording_and_paths_rejected(self):
        b=self.bridge;b.start_session('Room','trial')
        self.addCleanup(lambda: b.finish_session() if b.recording else None)
        with self.assertRaises(ValueError):b.start_session('Room','trial')
        for path in ['../README','..','a/b','C:\\file']:
            with self.assertRaises(ValueError):b.session_csv(path)

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.state=Bridge(self.tmp.name)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(self.state,'test-access-token'))
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start()
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown();self.server.server_close();self.worker.join()
        if self.state.recording:self.state.finish_session()

    def request(self,path,method='GET',body=None,headers=None):
        c=HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        c.request(method,path,body,headers or {});r=c.getresponse();data=r.read();c.close()
        return r.status,json.loads(data)

    def test_token_and_origin(self):
        self.assertEqual(self.request('/api/status')[0],401)
        headers={'Authorization':'Bearer test-access-token'}
        status,data=self.request('/api/status',headers=headers)
        self.assertEqual(status,200);self.assertEqual(data['source'],'sensor')
        self.assertEqual(data['assessment']['state'],'unknown')
        headers['Origin']='https://unrelated.example'
        self.assertEqual(self.request('/api/status',headers=headers)[0],403)

    def test_recording_api_validation(self):
        headers={'Authorization':'Bearer test-access-token','Content-Type':'application/json'}
        self.assertEqual(self.request('/api/sessions/start','POST','{}',headers)[0],400)
        status,data=self.request('/api/sessions/start','POST',json.dumps({'room':'Office','kind':'study'}),headers)
        self.assertEqual(status,200);self.assertEqual(data['kind'],'study')
        self.assertEqual(self.request('/api/sessions/finish','POST','{}',headers)[0],200)
        self.assertEqual(self.request('/api/sessions',headers=headers)[1][0]['room'],'Office')

if __name__=='__main__':unittest.main()
