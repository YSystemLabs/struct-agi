"""Regression tests for the independent audit tracks."""
import unittest
import numpy as np
from random import Random

from crop import compile_grid,period,infer
from boundary import render
from guard import protect
from veto import preserve
from compose import expand
from replay import contacts,History,effect
from transfer import generate, combined
from split import digest


class Checks(unittest.TestCase):
    def test_alias_margins(self):
        sample=dict(input=[[1,0,1,0],[3,2,3,2]],output=[[1,0],[3,2]])
        q=[[0,1,0,0,1,0],[2,2,1,2,2,1]]
        result=infer(dict(demos=[sample],query=q))
        self.assertEqual(result['pred'],digest([r[:3] for r in q]))
        self.assertEqual(period(np.asarray(q).T),3)

    def test_no_blank_crop(self):
        answers,proposals,count=compile_grid([[3]])
        self.assertEqual(count,0)
        self.assertFalse(answers)
        self.assertFalse(proposals)

    def test_witnesses(self):
        rng=Random(302)
        for _ in range(15):
            for kind in ['palette','diagonal']:
                _,a,b=render(rng,kind,4,False)
                self.assertEqual(a,b)
                _,a,b=render(rng,kind,4,True)
                self.assertNotEqual(a,b)

    def test_guard_alternate_meaning(self):
        demos=[dict(input=[[7,7,0]],output=[[4,4,0]])]
        query=[[7,0,0]]
        pred=[[4,0,0]]
        self.assertEqual(protect(demos,query,pred),query)
        self.assertEqual(preserve(demos,query,pred),pred)

    def test_unseen_ink_role(self):
        demos=[dict(input=[[0,2,0]],output=[[3,2,3]])]
        query=[[0,0,6]]
        self.assertEqual(preserve(demos,query,[[3,3,3]]),[[3,3,6]])

    def test_direction_pair(self):
        x=[[0,5,0],[0,0,5],[0,0,0]]
        d={f.name:z for f,z in expand(x).items()}
        self.assertTrue(d['equal(0,3)'][4])
        self.assertFalse(d['both(0,1)'][4])
        self.assertEqual(len([k for k in d if k.startswith('equal(')]),28)

    def test_palette_switch(self):
        a=generate()
        self.assertEqual(len(a),168)
        for task in a.values():
            train=set(np.asarray(task[0]['input']).ravel())
            query=set(np.asarray(task[-1]['input']).ravel())
            self.assertEqual(train & query,{0})

    def test_previous_effect_only(self):
        grid=np.zeros((64,64),dtype=int)
        obs=(grid,0,'NOT_FINISHED',[1])
        h=History()
        t=h.predict(obs,1)
        self.assertFalse(h.past)
        next_frame=grid.copy()
        next_frame[2,1]=2
        y=effect(obs,(next_frame,0,'NOT_FINISHED',[1]))
        self.assertNotEqual(t[-1]['conditional'],y)
        h.update(t,y)
        self.assertEqual(h.predict(obs,1)[-1]['conditional'],y)

    def test_directional_contacts(self):
        x=np.zeros((64,64),dtype=int)
        x[0,0]=1
        tab=contacts(x)
        self.assertEqual(tab.sum(),4)
        self.assertEqual(tab[1,1,0],1)
        self.assertEqual(tab[1,3,0],1)
        self.assertEqual(tab[0,0,1],1)
