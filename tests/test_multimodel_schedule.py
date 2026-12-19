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
