import copy
import unittest
from evaluation.reliability.metrics import compare,attempt,dollar_cost,distribution

class ResourceMetricTests(unittest.TestCase):
    def case(self,arm,passed,tools,tokens=10):return {'arm':arm,'passed':passed,'trial':1,'task_id':'t','family':'cell','duration_s':20,'tool_calls':tools,'usage':{'input':tokens,'output':5,'cacheRead':3,'cacheWrite':2},'failure_class':'accepted' if passed else 'tool_limit'}
    def test_failures_remain_in_resource_cost_per_deliverable(self):
        good=self.case('new',True,5);bad=self.case('new',False,100);bad['trial']=2
        s={'protocol':{'planned_attempts':2},'cases':[good,bad]};before=copy.deepcopy(s);v=compare(s);g=v['groups']['new']
        self.assertEqual(g['resources']['tool_calls']['all_attempt_resources_per_accepted_deliverable'],105)
        self.assertEqual(g['successful_attempt_resources']['tool_calls']['median'],5);self.assertEqual(s,before)
    def test_unknown_cost_and_usage_not_imputed_zero(self):
        c=self.case('native',False,5);c.pop('usage');r=attempt(c)
        self.assertIsNone(r['pi_total_reported_tokens']);self.assertIsNone(r['estimated_usd']);g=compare({'cases':[c]})['groups']['native']
        self.assertIsNone(g['resources']['tokens_input']['sum']);self.assertIsNone(g['resources']['tool_calls']['all_attempt_resources_per_accepted_deliverable'])
    def test_cache_and_output_not_double_counted_reasoning(self):
        c=self.case('new',True,2);c['usage']['reasoning']=4;r=attempt(c)
        self.assertEqual(r['pi_input_exposure_tokens'],15);self.assertEqual(r['pi_total_reported_tokens'],20);self.assertEqual(r['reasoning_tokens'],4)
    def test_only_explicit_sourced_prices(self):
        u={'input':1_000_000,'output':2_000_000,'cacheRead':3,'cacheWrite':0}
        self.assertIsNone(dollar_cost(u,None))
        with self.assertRaises(ValueError):dollar_cost(u,{'currency':'USD'})
        self.assertIsNone(dollar_cost(u,{'currency':'USD','source':'internal','per_million':{'input':1,'output':2}}))
        self.assertEqual(dollar_cost(u,{'currency':'USD','source':'internal','per_million':{'input':1,'output':2,'cacheRead':0}}),5)
    def test_pairs_are_same_task_and_trial_and_duplicates_rejected(self):
        a=self.case('native',False,10);b=self.case('new',True,3);v=compare({'cases':[a,b]})
        self.assertEqual(v['paired_descriptive']['native__new']['only_second_passed'],1)
        self.assertEqual(v['paired_descriptive']['native__new']['first_minus_second_tools']['median'],7)
        with self.assertRaises(ValueError):compare({'cases':[a,b,b]})
    def test_incomplete_and_missing_resources_visible(self):
        c=self.case('new',True,4);c['duration_s']=float('nan');v=compare({'protocol':{'planned_attempts':4},'cases':[c]})
        self.assertFalse(v['cohort_complete']);self.assertEqual(v['groups']['new']['resources']['duration_s']['missing'],1)
        self.assertEqual(distribution([-3,1,4])['median'],1)

class EventUsageCoverageTests(unittest.TestCase):
    def test_unfinished_response_is_not_counted_as_zero_cost(self):
        import json,tempfile
        from pathlib import Path
        from evaluation.reliability.metrics import event_usage
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'events.jsonl';events=[{'type':'message_start','message':{'role':'assistant'}},{'type':'message_end','message':{'role':'assistant','usage':{'input':10,'output':4,'cacheRead':2,'cacheWrite':0}}},{'type':'message_start','message':{'role':'assistant'}}]
            p.write_text(''.join(json.dumps(e)+'\n' for e in events));v=event_usage(p)
            self.assertFalse(v['coverage']['complete']);self.assertEqual(v['tokens']['output'],4);self.assertIsNone(v['reasoning_tokens'])
    def test_unknown_reasoning_not_invented_and_complete_usage_checked(self):
        import json,tempfile
        from pathlib import Path
        from evaluation.reliability.metrics import event_usage
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'events.jsonl';p.write_text(json.dumps({'type':'message_start','message':{'role':'assistant'}})+'\n'+json.dumps({'type':'message_end','message':{'role':'assistant','usage':{'input':0,'output':3,'cacheRead':0,'cacheWrite':0}}})+'\n');v=event_usage(p)
            self.assertTrue(v['coverage']['complete']);self.assertIsNone(v['reasoning_tokens'])
