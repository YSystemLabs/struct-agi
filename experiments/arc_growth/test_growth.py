"""Small, data-free checks. Run from experiments/arc_growth with unittest discover."""
from pathlib import Path
from random import Random
from types import SimpleNamespace
import tempfile
import unittest
import numpy as np

from interval import Board,axes,AXES,PREDICATES,bounds,infer,choose
from panels import digest,write
from oracle import target,OFFSETS,RULES
from relation import Lattice
from search import propose
from program import Task
from score import paired,unseal
from run import locked
from regroup import FOUR,objects,candidates,origin
from render import anchors,apply,encode
from consensus import decide,compatible
from reuse import facts,compile_tree,execute


class Core(unittest.TestCase):
    def test_integrity(self):
        locked()

    def test_seal(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'f.json'
            write(p,{'data':1})
            write(str(p)+'.seal',digest({'data':1}))
            self.assertEqual(unseal(p),{'data':1})
            p.write_text('{}')
            with self.assertRaises(ValueError):unseal(p)

    def test_paired(self):
        self.assertEqual(paired({1,2},{2,3})['p'],1.0)
        self.assertEqual(paired(set(range(6)),set())['p'],.03125)

    def test_lattice_boundaries(self):
        z=Lattice([[[0,0,1],[0,0,0]],[[2,0,2]]])
        self.assertEqual(z.move((0,1)).tolist(),[1,2,-1,4,5,-1,7,8,-1])
        self.assertEqual(z.walk((0,1))[1].tolist()[:6],[2,1,0,0,0,0])

    def test_query_changes_do_not_change_scores(self):
        d=[dict(input=[[1,0,1,0,0]],output=[[1,2,1,0,0]])]
        t=[Task(dict(demos=d,query=q)) for q in ([[2,0,0,0,2]],[[7,7],[7,5]])]
        self.assertEqual(t[0].scores,t[1].scores)
        self.assertEqual(len(set(sum(propose('guided',t[0].scores),()))),6)
        with self.assertRaises(ValueError):Task(dict(demos=d,query=[[1]],gold=[[4]]))

    def test_round_trip(self):
        t=Task(dict(demos=[dict(input=[[0,2,0]],output=[[0,2,0]])],query=[[1,2,3]]))
        self.assertEqual(t.infer('guided')['answers'][0]['grid'],[[1,2,3]])


class Soundness(unittest.TestCase):
    def test_different_implementations(self):
        self.assertEqual(AXES,OFFSETS)
        self.assertEqual(PREDICATES,RULES)
        self.assertEqual(len(AXES),40)
        grid=[[2,0,1,0],[0,3,0,3],[1,2,0,1],[0,0,3,2]]
        offsets=axes(1)
        b=Board(grid,offsets)
        for mask in range(1<<len(offsets)):
            active=[v for j,v in enumerate(offsets) if mask>>j&1]
            for j,name in enumerate(RULES):
                self.assertEqual(b.evaluate(mask)[j],b.label(target(grid,active,name)))

    def test_exhaustive_interval_validation(self):
        # For each induced mask, check EVERY matching model, including possibly different rules.
        rand=Random(217)
        offsets=axes(1)+((2,0),(0,2))
        def board():
            return Board([[rand.choice([0,0,1,2,3]) for j in range(5)] for i in range(5)],offsets)
        for _ in range(5):
            b,d,q=board(),board(),board()
            worlds={}
            for mask in range(1<<len(offsets)):
                for p in range(len(PREDICATES)):
                    key=b.evaluate(mask)[p],d.evaluate(mask)[p]
                    worlds.setdefault(key,[]).append((p,mask,q.evaluate(mask)[p]))
            for (y,z),truths in worlds.items():
                viable=infer([(b,y),(d,z)])
                lo,hi=bounds(viable,q)
                for p,mask,answer in truths:
                    self.assertTrue(any(t.predicate==p and not (t.lo & ~mask or mask & ~t.hi)
                                        for t in viable))
                    self.assertFalse(lo & ~answer or answer & ~hi)

    def test_impossible_cases(self):
        x=Board([[1,2]])
        self.assertEqual(infer([(x,1)]),[])
        with self.assertRaises(ValueError):Board([[0]]).label([[3]])
        with self.assertRaises(ValueError):bounds([],x)

    def test_selection(self):
        q=Board([[1,0,1]])
        pool=[q,q,q]
        bands=infer([(q,3)])
        self.assertEqual(choose('active',pool,[0],bands),1)
        self.assertEqual(choose('dense',pool,[0],bands),1)


class Actions(unittest.TestCase):
    def test_minimum_questions(self):
        from ask import minimum,separation
        self.assertEqual(separation(('x','x','x')),0)
        self.assertEqual(separation(('x','y','z')),7)
        self.assertEqual(minimum({1:3,2:3,3:5,4:0}),([1,3],7,1/3))
        self.assertEqual(minimum({1:0,2:7,3:3}),([2],7,1/3))
        self.assertEqual(minimum({1:0}),([],0,0))

    def test_conflict_consensus(self):
        past=[(np.array([0,1]),'a'),(np.array([1,2]),'b')]*2
        self.assertEqual(decide(compatible(past,np.array([1,2])))['twice'],'b')
        self.assertNotIn('agreement',decide(compatible(past,np.array([0,2]))))
        self.assertNotIn('agreement',decide(compatible(past,np.array([1,3]))))

    def test_anchor_and_guard(self):
        x=np.array([[0,1,1,0]])
        y=np.array([[0,2,1,0]])
        masks=encode(x,y,anchors(x))
        bank={(18,1):[((4,masks[18,1][4]),1)]}
        z=np.array([[0,0,1,1]])
        self.assertEqual(apply(z,anchors(z),bank,[(18,1)])[0].tolist(),[[0,0,2,1]])
        self.assertEqual(apply(z,{4:(0,1)},bank,[(18,1)])[0].tolist(),z.tolist())

    def test_objects_and_ambiguity(self):
        nodes=frozenset([(0,0),(1,1),(1,2)])
        self.assertEqual(len(objects(nodes,FOUR)),2)
        self.assertEqual(len(objects(nodes,((1,1),(0,1)))),1)
        mask=np.array([[1,1,0,1,1]])
        self.assertIsNone(origin(mask,16,dict(relation=FOUR,conditions={6:2}),0))

    def test_new_relation_after_conflict(self):
        carrier=frozenset([(2,1),(2,2),(3,1),(3,2)])
        distractor=frozenset([(0,0)])
        old=[(carrier,frozenset([(2,1),(3,1)]))]
        models=candidates(old,(carrier|distractor,carrier))
        self.assertTrue(models)
        self.assertEqual(models[0]['lost'],0)
        self.assertTrue(models[0]['relation'])

    def test_effect_rule(self):
        x=np.array([[0,1],[0,2],[1,3],[1,4]])
        t=compile_tree(x,np.array(['a','a','b','b']),2)
        self.assertEqual(execute(t,np.array([1,0])),'b')
        self.assertEqual(execute(t,np.array([0,4])),'a')
        self.assertEqual(facts(np.zeros((64,64),dtype=int))[0],4096)


if __name__=='__main__':unittest.main()
