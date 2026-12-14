"""Scientific parser regressions using explicit clocks and known waveforms."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from autocarp import science as s
from autocarp.studies import run_study


class ScienceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)

    def igb(self,endian='little_endian',unit='mV'):
        p=self.root/'vm.igb'
        header=f'x:2 y:1 z:1 t:3 type:float systeme:{endian} inc_t:2 org_t:5 dim_t:4 unites_t:ms unites:{unit}'
        p.write_bytes(header.encode().ljust(1024,b' ')+struct.pack(('<' if endian=='little_endian' else '>')+'6f',-80,-80,20,-10,30,20))
        return p

    def test_igb_uses_increment_and_origin_not_duration_or_timedt(self):
        p=self.igb();info=s.igb_info(p)
        self.assertEqual(info['time_end_ms'],9)
        self.assertEqual(s.igb_trace(p,1)['time_ms'],[5,7,9])
        self.assertEqual(s.igb_trace(p,1)['values'],[-80,-10,20])

    def test_big_endian_is_respected(self):
        self.assertEqual(s.igb_trace(self.igb('big_endian'),0)['values'],[-80,20,30])

    def test_truncation_is_rejected(self):
        p=self.igb();p.write_bytes(p.read_bytes()[:-4])
        with self.assertRaises(s.ScienceError):s.igb_info(p)

    def test_activation_crossing_and_never_activated_nodes(self):
        p=self.igb();result=s.activation_times(p)
        self.assertAlmostEqual(result['activation_ms'][0],6.6)
        self.assertAlmostEqual(result['activation_ms'][1],7+2/3)
        self.assertEqual(s.activation_times(p,50)['unactivated_nodes'],2)
        self.assertEqual(s.activation_times(p,50)['activation_ms'],[None,None])

    def test_activation_requires_voltage_units(self):
        with self.assertRaises(s.ScienceError):s.activation_times(self.igb(unit='uM'))

    def test_mesh_units_are_explicit_and_convert_to_mm(self):
        p=self.root/'mesh.pts';p.write_text('2\n0 0 0\n2000 0 0\n')
        self.assertEqual(s.mesh_info(p,'um')['extent_mm'],[2,0,0])
        with self.assertRaises(s.ScienceError):s.mesh_info(p,'unknown')
        speed=s.conduction_speed(self.igb(),p,0,1,'um')
        self.assertAlmostEqual(speed['speed_m_per_s'],1.875)

    def bench(self):
        t=list(range(101));v=[]
        for i in t:
            if i<=5:value=-80
            elif i<=7:value=-80+60*(i-5)
            elif i<=87:value=40-1.5*(i-7)
            else:value=-80
            v.append(value)
        (self.root/'model.t.bin').write_bytes(struct.pack('<101d',*t))
        (self.root/'model.Vm.bin').write_bytes(struct.pack('<101d',*v))
        h=self.root/'model_header.txt';h.write_text('0 # is bigendian\nmodel.t.bin Real 8 101\nmodel.Vm.bin Real 8 101\n')
        return h

    def test_complete_beat_apd90_definition_and_interpolation(self):
        result=s.cell_metrics(self.bench(),100)
        self.assertEqual(len(result['beats']),1)
        self.assertAlmostEqual(result['last_beat']['activation_ms'],5.5)
        self.assertAlmostEqual(result['last_beat']['repolarization90_ms'],79)
        self.assertAlmostEqual(result['last_beat']['apd90_ms'],73.5)

    def test_bench_binary_width_mismatch_rejected(self):
        h=self.bench();(self.root/'model.t.bin').write_bytes(b'bad')
        with self.assertRaises(s.ScienceError):s.bench_trace(h)

    def test_unknown_study_model_and_existing_output_cannot_trigger_substitution(self):
        with self.assertRaises(s.ScienceError):run_study('missing',self.root/'new')
        with self.assertRaises(s.ScienceError):run_study('cell-pacing',self.root/'new',{'model':'unknown'})
        with self.assertRaises(s.ScienceError):run_study('cell-pacing',self.root)
        self.assertFalse((self.root/'new').exists())

    def test_bench_table_parser_distinguishes_captured_premature_beats(self):
        p=self.root/'apd.dat';p.write_text('# Header\n1 * 0 280 220 210 10 40 -80 100\n2 P 0 250 150 220 10 40 -80 500\n')
        result=s.restitution_summary(p)
        self.assertEqual(result['captured_premature_beats'],1)
        self.assertEqual(result['rows'][0]['di_ms'],210)
        self.assertEqual(result['apd90_min_ms'],250)
        self.assertEqual(result['apd90_max_ms'],280)
