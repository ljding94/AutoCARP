"""Verify runtime bounds using local fake agents, without paying for model calls."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from evaluation.ca09.bounded import Limits,run,complete_events


class EvalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)

    def execute(self,script,limits,ready=lambda:False):
        return run([sys.executable,'-u','-c',script],self.root,os.environ,self.root/'events.jsonl',self.root/'stderr.log',limits,ready)

    def test_valid_artifact_stops_an_agent_that_keeps_working(self):
        script='from pathlib import Path\nimport time\nPath("answer.json").write_text("{\\"value\\": 42}")\ntime.sleep(20)'
        def ready():
            try:return json.loads((self.root/'answer.json').read_text())=={'value':42}
            except (OSError,ValueError):return False
        r=self.execute(script,Limits(seconds=10,stable_seconds=.1),ready)
        self.assertEqual(r['stop_reason'],'evidence_ready');self.assertTrue(r['evidence_ready']);self.assertLess(r['duration_s'],2)
        self.assertNotEqual(r['exit_code'],0,'A controlled stop must not invent a clean process exit')

    def test_repeated_calls_without_artifact_progress_are_cut_off(self):
        script='import json,time\nwhile True:\n print(json.dumps({"type":"tool_execution_start","toolName":"bash","args":{"command":"same-check"}}),flush=True)\n time.sleep(.05)'
        r=self.execute(script,Limits(seconds=10,repeated_calls=3))
        self.assertEqual(r['stop_reason'],'repeated_call_without_artifact_progress');self.assertLess(r['duration_s'],2)

    def test_different_tool_calls_still_obey_total_tool_budget(self):
        script='import json,time\ni=0\nwhile True:\n print(json.dumps({"type":"tool_use","part":{"tool":"bash","state":{"input":{"command":str(i)}}}}),flush=True)\n i+=1\n time.sleep(.05)'
        r=self.execute(script,Limits(seconds=10,tools=3))
        self.assertEqual(r['stop_reason'],'tool_limit');self.assertLess(r['duration_s'],2)

    def test_invalid_or_missing_evidence_cannot_trigger_success(self):
        r=self.execute('import time;time.sleep(20)',Limits(seconds=.2),lambda:False)
        self.assertEqual(r['stop_reason'],'time_limit');self.assertFalse(r['evidence_ready']);self.assertLess(r['duration_s'],2)

    def test_expected_stop_can_leave_a_partial_event_without_losing_raw_log(self):
        source=self.root/'raw.jsonl';source.write_text('{"type":"agent_start"}\n{"type":')
        original=source.read_bytes();target=self.root/'complete.jsonl'
        self.assertEqual(complete_events(source,target),1)
        self.assertEqual(source.read_bytes(),original)
        self.assertEqual(json.loads(target.read_text()),{'type':'agent_start'})

    def test_command_logs_may_contain_non_object_json(self):
        r=self.execute('print("[]");print("42");print("plain log")',Limits(seconds=2))
        self.assertEqual(r['exit_code'],0)
        self.assertEqual(r['stop_reason'],'process_exit')


if __name__=='__main__':unittest.main()
