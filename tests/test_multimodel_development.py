import unittest
from evaluation.multimodel.development import development_tasks,feature_call_observed


class SmallDevelopmentGateTests(unittest.TestCase):
    def test_selects_two_exact_frozen_descriptors_without_rewriting_budgets(self):
        cell={'id':'cell-475','seconds':360,'prompt':'unchanged'};trace={'id':'trace-real-window','seconds':300}
        result=development_tasks([{'id':'unrelated'},trace,cell])
        self.assertIs(result[0],cell);self.assertIs(result[1],trace)
        with self.assertRaises(ValueError):development_tasks([cell,cell,trace])
        with self.assertRaises(ValueError):development_tasks([cell])

    def test_observed_pi_args_shape_distinguishes_helper_adoption_from_manual_json(self):
        self.assertFalse(feature_call_observed([{'name':'bash','args':{'command':'python make_completion.py'}}],'cell-475'))
        self.assertTrue(feature_call_observed([{'name':'bash','args':{'command':'autocarp workflow\nexport "$PWD" --json'}}],'cell-475'))
        self.assertTrue(feature_call_observed([{'name':'mcp__autocarp__manage_workflow','args':{'params':{'action':'export'}}}],'cell-475'))
        self.assertTrue(feature_call_observed([{'name':'mcp__autocarp__analyze_output','args':{'operation':'recording-bundle'}}],'trace-real-window'))
        self.assertFalse(feature_call_observed([{'name':'read','args':{'path':'recording-bundle.md'}}],'trace-real-window'))
        self.assertTrue(feature_call_observed([{'name':'mcp__autocarp__complete_study','args':{'workspace':'/study','recording_path':'inputs/vm.igb'}}],'trace-real-window'))
        self.assertFalse(feature_call_observed([{'name':'mcp__autocarp__complete_study','args':{'recording_path':'inputs/vm.igb'}}],'cell-475'))
        self.assertTrue(feature_call_observed([{'name':'mcp__autocarp__analyze_recording','args':{'recording_path':'inputs/vm.igb'}}],'trace-real-window'))
        self.assertFalse(feature_call_observed([{'name':'mcp__autocarp__analyze_recording','args':{'recording_path':'inputs/vm.igb'}}],'cell-475'))
