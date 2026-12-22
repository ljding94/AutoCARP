import unittest
from evaluation.multimodel.breadth import predecessor_tasks,require_predecessor


class BreadthGateTests(unittest.TestCase):
    def fixture(self):
        checks={k:True for k in ('completion_contract','resolved_parameters','reported_measurements','independent_raw_science','plot_clock_and_values','project_isolation_selftest','agent_finished','no_live_case_processes','valid_timing','inputs_unchanged')}
        return {'complete':True,'gate_passed':True,'records':[{'model':m,'task_id':t,'passed':True,'helper_call_observed':True,'checks':dict(checks)} for m in ('mistral5flash','gemma31b') for t in ('cell-475','trace-real-window')]}
    def test_fixed_family_order_and_same_candidate_requirement(self):
        self.assertEqual(predecessor_tasks('restitution'),('cell-475','trace-real-window'))
        self.assertEqual(predecessor_tasks('tissue'),('restitution-575',))
        self.assertEqual(predecessor_tasks('organ'),('slab-dx450',));self.assertEqual(predecessor_tasks('report'),('organ-175',))
        require_predecessor(self.fixture(),{'candidate_commit':'same'},'same','restitution')
        with self.assertRaises(ValueError):require_predecessor(self.fixture(),{'candidate_commit':'old'},'new','restitution')
    def test_incomplete_failed_duplicate_and_unverified_gates_do_not_expand(self):
        for change in ('incomplete','failed','duplicate','missing_check','no_adoption'):
            d=self.fixture()
            if change=='incomplete':d['complete']=False
            elif change=='failed':d['records'][0]['passed']=False
            elif change=='duplicate':d['records'][0]=d['records'][1]
            elif change=='missing_check':del d['records'][0]['checks']['inputs_unchanged']
            else:d['records'][0]['helper_call_observed']=False
            with self.subTest(change=change),self.assertRaises(ValueError):require_predecessor(d,{'candidate_commit':'same'},'same','restitution')

    def test_historical_ergo_results_do_not_unlock_mistral_breadth(self):
        result = self.fixture()
        for row in result['records']:
            if row['model'] == 'mistral5flash':
                row['model'] = 'ergo'
        with self.assertRaises(ValueError):
            require_predecessor(result, {'candidate_commit': 'same'}, 'same', 'restitution')
