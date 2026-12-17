import copy
import unittest

import floorplan


class FloorplanTest(unittest.TestCase):
    def setUp(self):
        self.plan={"rooms":[{"points":[[0,0],[4,0],[4,2],[2,2],[2,4],[0,4]]},
                            {"points":[[4,0],[6,0],[6,2],[4,2]]}],
                   "doors":[{"a":[4,0.5],"b":[4,1.5]}]}

    def test_concave_rooms_and_real_door(self):
        floorplan.validate(self.plan)
        for points in ([[0,0],[4,3],[0,4],[3,0]],[[0,0],[4,0],[1,0],[1,1]]):
            with self.subTest(points=points),self.assertRaises(ValueError):
                floorplan.validate({"rooms":[{"points":points}],"doors":[]})
        for gap in ({"a":[4,1],"b":[5,1]},self.plan["doors"][0]):
            with self.subTest(gap=gap),self.assertRaises(ValueError):
                floorplan.validate(dict(self.plan,doors=self.plan["doors"]+[gap]))
        for pts in ([[0,0],[4,0],[4,2],[0,2]], [[.2,.2],[1,.2],[1,1],[.2,1]]):
            with self.subTest(overlap=pts),self.assertRaises(ValueError):
                floorplan.validate(dict(self.plan,rooms=self.plan["rooms"]+[{"points":pts}]))
        for change in ({"doors":[{"a":[4,0],"b":[4,.5]}]},
                       {"rooms":self.plan["rooms"]+[{"points":[[9,0],[10,0],[10,1]]}]}):
            with self.assertRaises(ValueError):
                floorplan.validate(dict(self.plan,**change))

    def test_structure_lock_does_not_lock_exhibits(self):
        cfg={"architecture":self.plan,"removedParts":["C1-1"]}
        self.assertFalse(floorplan.structure_changed(cfg,dict(cfg,removedParts=["D1-1"])))
        self.assertTrue(floorplan.structure_changed(cfg,dict(cfg,removedParts=["A2-1"])))
        self.assertTrue(floorplan.structure_changed(cfg,{}))
        modified=copy.deepcopy(cfg)
        modified["architecture"]["doors"]=[]
        self.assertTrue(floorplan.structure_changed(cfg,modified))

    def test_partition_must_not_span_concave_void_or_exceed_height(self):
        g={"a":[.5,.5],"b":[1.5,3],"height":2.2}
        floorplan.validate(dict(self.plan,grilles=[g]))
        for bad in (dict(g,height=6),dict(g,a=[3.7,1.8],b=[1.8,3.8]),dict(g,b=g["a"])):
            with self.assertRaises(ValueError):
                floorplan.validate(dict(self.plan,grilles=[bad]))
