import unittest
from collections import Counter
from evaluation.multimodel.run import schedule,ARMS

class MatchedScheduleTests(unittest.TestCase):
    def test_every_arm_same_task_and_trial_balanced_first_positions(self):
        tasks=[{'id':str(i),'seconds':100+i} for i in range(18)];plan=list(schedule(tasks))
        self.assertEqual(len(plan),54)
        self.assertEqual(Counter(plan[i][2] for i in range(0,54,3)),{a:6 for a in ARMS})
        for i,task in enumerate(tasks):
            group=plan[i*3:i*3+3];self.assertEqual({x[2] for x in group},set(ARMS));self.assertTrue(all(x[0] is task and x[1]==1 for x in group))
    def test_repeat_order_still_records_every_arm_without_selection(self):
        self.assertEqual(len(list(schedule([{'id':'x'}],3))),9)
    def test_small_development_keeps_both_original_task_objects(self):
        tasks=[{'id':'cell-475','seconds':360},{'id':'trace-real-window','seconds':300}]
        plan=list(schedule(tasks,arms=('revised_plugin',)))
        self.assertEqual([(t['id'],trial,arm) for t,trial,arm in plan],[('cell-475',1,'revised_plugin'),('trace-real-window',1,'revised_plugin')])
        self.assertIs(plan[0][0],tasks[0]);self.assertIs(plan[1][0],tasks[1])
    def test_empty_unknown_and_duplicate_arm_sets_refused(self):
        for arms in ((),('unknown',),('native','native')):
            with self.subTest(arms=arms),self.assertRaises(ValueError):list(schedule([{'id':'x'}],arms=arms))
