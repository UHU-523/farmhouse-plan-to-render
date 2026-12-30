"""Synthetic gates. Inspect the mesh, including upright triangles with no plan area."""
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'vendor')]
from shapely.geometry import MultiPoint, Polygon, box
from shapely.affinity import translate
from scheme_scene import Scene, landscape


class GateMesh(unittest.TestCase):
    def draw(self, land, site):
        scene = Scene(land)
        landscape(scene, land, box(1, 3, 6, 15), site, None)
        return scene

    def test_oblique_two_gates(self):
        land = Polygon([(0,.5),(7.1,0),(7.1,18.1),(0,17)])
        front = [(3.18,.2761),(3.18,2.4),(4.38,2.4),(4.38,.1915)]
        back = [(5.101,17.7903),(5.101,15.9),(3.901,15.9),(3.901,17.6044)]
        for opts in ({}, {'boundary_fit': {'allowance_m': .12}}):
            scene = self.draw(land, dict(opts, paving_outline=front, secondary_path=back))
            self.assertEqual(scene.stats['gates'], 2)
            ox, oy = scene.origin
            paths = translate(Polygon(front).union(Polygon(back)), -ox, -oy)
            fence = [g for g in scene.groups.values()
                     if g['name'] in ('Boundary','Coping','GateCap','GateCheek')]
            self.assertEqual(len(fence),4)
            for g in fence:
                for face in g['f']:
                    hull = MultiPoint([g['v'][i][:2] for i in face]).convex_hull
                    self.assertFalse(paths.intersects(hull), (g['name'], hull))
                    self.assertTrue(land.buffer(.000002).covers(translate(hull, ox, oy)))

    def test_wall_width_and_no_speculative_opening(self):
        land = box(0,0,8,18)
        for allowance, wall in ((None,.22),(.12,.12),(12,.22)):
            site = {'boundary_fit': {'allowance_m':allowance},
                    'paving_outline':list(box(1,1,2,2).exterior.coords)}
            scene = self.draw(land, site)
            self.assertEqual(scene.stats['gates'], 0)
            self.assertAlmostEqual(scene.stats['fence_m2'],land.area-land.buffer(-wall).area,4)

    def test_unit_path(self):
        land = box(0,0,8,18)
        site = {'unit_paths': [list(box(2,0,3.1,3).exterior.coords)]}
        self.assertEqual(self.draw(land, site).stats['gates'],1)


if __name__ == '__main__':
    unittest.main()
