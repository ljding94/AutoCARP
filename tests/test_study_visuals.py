"""Scientific visualization checks use controlled clocks and captured responses."""
import base64
import csv
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.environ.get('AUTOCARP_CARPUTILS_PYTHON'), 'Scientific Python not configured')
class StudyVisualTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vm = self.root/'vm.igb'
        header = 'x:2 y:1 z:1 t:3 type:float systeme:little_endian inc_t:2 org_t:5 dim_t:4 unites_t:ms unites:mV'
        self.vm.write_bytes(header.encode().ljust(1024,b' ')+struct.pack('<6f',-80,-80,20,-10,30,-5))
        self.points = self.root/'mesh.pts'; self.points.write_text('2\n0 0 0\n2000 0 0\n')

    def invoke(self, operation, path, **options):
        env = {**os.environ, 'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'src')}
        prefix = self.root/operation
        result = subprocess.run([os.environ['AUTOCARP_CARPUTILS_PYTHON'],'-m','autocarp.study_visuals',operation,str(path),json.dumps({'output_prefix':str(prefix),**options})], env=env,text=True,capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr[-1000:])
        return json.loads(prefix.with_suffix('.json').read_text()),list(csv.reader(prefix.with_suffix('.csv').read_text().splitlines()))

    def test_restitution_uses_captured_rows_and_preceding_di(self):
        path = self.root/'restitution.dat'
        path.write_text('1 * 0 280 220 210 10 40 -80 100\n2 P 0 250 150 220 10 40 -80 500\n')
        result,rows = self.invoke('plot-restitution',path)
        self.assertEqual(rows,[['preceding_di_ms','apd90_ms'],['220.0','250.0']])
        self.assertEqual(result['scientific_verification'],'not_performed')

    def test_no_captured_s2_produces_an_explicit_empty_result_without_fabricating_points(self):
        path=self.root/'restitution.dat';path.write_text('1 * 0 280 220 210 10 40 -80 100\n')
        result,rows=self.invoke('plot-restitution',path)
        self.assertEqual(rows,[['preceding_di_ms','apd90_ms']])
        self.assertEqual(result['captured_s2_beats'],0)
        self.assertEqual(result['outcome'],'no_captured_s2')
        self.assertEqual(result['source']['sha256'],__import__('hashlib').sha256(path.read_bytes()).hexdigest())

    def test_activation_preserves_unactivated_nodes_and_real_clock(self):
        result,rows = self.invoke('plot-activation',self.vm,points_path=str(self.points),coordinate_unit='um')
        active = next(row for row in rows[1:] if row[0]=='0'); inactive = next(row for row in rows[1:] if row[0]=='1')
        self.assertAlmostEqual(float(active[-1]),6.6)
        self.assertEqual(inactive[-1],'')
        self.assertEqual(result['unactivated_nodes'],1)
        self.assertEqual(float(inactive[1]),2,'Coordinates must convert um to mm')

    def test_animation_uses_only_saved_frames_and_discloses_playback(self):
        result,rows = self.invoke('animate',self.vm,points_path=str(self.points),coordinate_unit='um',fps=2,frame_stride=2)
        self.assertEqual(result['recorded_times_ms'],[5,9])
        self.assertEqual(result['recorded_frame_indices'],[0,2])
        self.assertEqual(rows,[['source_frame','time_ms'],['0','5.0'],['2','9.0']])
        self.assertTrue((self.root/'animate.gif').read_bytes().startswith(b'GIF8'))

    def test_calibration_plots_actual_history_not_final_summary_as_iteration_one(self):
        path=self.root/'results.dat';path.write_text('0.55 0.12524 0.44985 0.09796\n')
        (self.root/'table.dat').write_text('res vel CV model\n200 0.647 0.6473 model\n200 0.551 0.5509 model\n200 0.550 0.5500 model\n')
        result,rows=self.invoke('plot-cv',path,target_m_per_s=.55)
        self.assertEqual(rows,[['calibration_iteration','speed_m_per_s'],['0','0.6473'],['1','0.5509'],['2','0.55']])
        self.assertEqual(result['history_rows_count'],3)
        self.assertEqual(result['history_source']['sha256'],__import__('hashlib').sha256((self.root/'table.dat').read_bytes()).hexdigest())
