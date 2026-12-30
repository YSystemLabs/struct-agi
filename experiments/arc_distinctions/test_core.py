import tempfile
import unittest
from pathlib import Path
import numpy as np

from observations import observe, partition, sight, DIRS, offsets, aggregate
from induce import learn, execute, bits, build, Induction, ARMS, spaced
from experiment import seal, unseal, run_case, sign
from split import eligible, panel


class Relations(unittest.TestCase):
    def test_diagonal(self):
        x=np.array([[4,0],[0,4]])
        self.assertEqual(partition(x,"ink","4",0).max(),2)
        self.assertEqual(partition(x,"ink","8",0).max(),1)

    def test_color_vs_support(self):
        x=np.array([[5,7,0,5]])
        self.assertEqual(partition(x,"ink","4",0)[0].tolist(),[1,1,0,2])
        self.assertEqual(partition(x,"color","4",0).max(),4)
        self.assertEqual(partition(x,"color","any",0).max(),3)

    def test_degenerate(self):
        for grid in ([[6]],[[0,0,0]],[[3],[8],[3]]):
            a=observe(grid)
            self.assertEqual(len(a),396)
            self.assertEqual(len({f.name for f in a}),len(a))
            self.assertTrue(all(arr.size==np.size(grid) for arr in a.values()))
            self.assertTrue(all(0<=arr.min() and arr.max()<=9 for f,arr in a.items() if f.copy))

    def test_directions_independent_oracle(self):
        rng=np.random.default_rng(101)
        for h,w in [(7,9),(1,4),(5,1)]:
            x=rng.choice([0,0,0,4,6],size=(h,w))
            for dr,dc in DIRS:
                value,distance=sight(x,0,dr,dc)
                neighbor=offsets(x,dr*2,dc*2,0)
                for i,j in np.ndindex(x.shape):
                    a,b=i+dr*2,j+dc*2
                    self.assertEqual(neighbor[i,j], x[a,b] if 0<=a<h and 0<=b<w else 0)
                    for t in range(1,max(h,w)+2):
                        a,b=i+dr*t,j+dc*t
                        if not (0<=a<h and 0<=b<w):
                            self.assertEqual((value[i,j],distance[i,j]),(0,0))
                            break
                        if x[a,b]!=0:
                            self.assertEqual((value[i,j],distance[i,j]),(x[a,b],t))
                            break

    def test_edge_count(self):
        x=np.array([[0,1,1],[0,1,0],[0,0,0]])
        q={k:v for k,v,_ in aggregate(x,partition(x,'ink','4',0),0)}
        self.assertEqual(q['size'][0,1],3)
        self.assertEqual(q['edges'][0,1],2)
        self.assertEqual(q['gap'][0,1],1)


class Fit(unittest.TestCase):
    sample=[dict(input=[[0,2,0,2,0],[0,0,0,0,0]],output=[[0,2,3,2,0],[0,0,0,0,0]]),
            dict(input=[[0,0,0,0,0],[2,0,0,0,2]],output=[[0,0,0,0,0],[2,3,3,3,2]])]

    def test_without_labels(self):
        with self.assertRaises(ValueError):
            run_case(dict(demos=self.sample,query=[[2]],answer=[[3]]))

    def test_prediction_independent_of_query_in_fitting(self):
        a=learn(self.sample,[[0]],['full'])['full'][1]
        b=learn(self.sample,[[3,2],[4,7]],['full'])['full'][1]
        self.assertEqual(a,b)
        self.assertIn('program',a)
        for p in self.sample:
            self.assertEqual(execute(a['program'],p['input']),p['output'])

    def test_unsupported_dimensions(self):
        with self.assertRaises(ValueError):
            learn([dict(input=[[1,0]],output=[[1]])],[[0]])

    def test_contradiction(self):
        demos=[dict(input=[[1]],output=[[y]]) for y in [0,2]]
        self.assertIsNone(learn(demos,[[1]],['full'])['full'][0])

    def test_control(self):
        a=learn(self.sample,[[2,0,0,2]],['full','fixed','matched','shuffle'])
        self.assertLessEqual(a['matched'][1]['tests'],a['fixed'][1]['tests'])
        self.assertLessEqual(a['matched'][1]['leaves'],a['fixed'][1]['leaves'])
        self.assertEqual(a['shuffle'],learn(self.sample,[[2,0,0,2]],['shuffle'])['shuffle'])
        self.assertEqual(a['full'][0],[[2,3,3,2]])

    def test_leading_bits(self):
        self.assertEqual(bits([1,0,1,0,1]),21)
        self.assertEqual(spaced([0,1,2,3],0),[])

    def test_identity(self):
        a=learn([dict(input=[[2]],output=[[2]])],[[3,4]])
        self.assertTrue(all(x[0]==[[3,4]] for x in a.values()))

    def test_sign(self):
        self.assertEqual(sign(6,0),0.03125)
        self.assertEqual(sign(0,0),1)
        self.assertEqual(sign(4,3),1)

    def test_split_filter(self):
        self.assertTrue(eligible(self.sample))
        self.assertFalse(eligible([]))
        self.assertFalse(eligible(self.sample+[dict(input=[[0,1]],output=[[0]])]))
        self.assertIn(panel('example'),('dev','confirm'))

    def test_seal(self):
        with tempfile.TemporaryDirectory() as d:
            name=Path(d)/'r'
            seal([1],name)
            self.assertEqual(unseal(name),[1])
            with self.assertRaises(FileExistsError):
                seal([2],name)
            Path(str(name)+'.json').write_text('[2]')
            with self.assertRaises(ValueError):
                unseal(name)
