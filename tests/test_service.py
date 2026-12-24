"""Service-level tests for the plan-to-render pipeline (no Blender needed)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import render_service

SAMPLE = ROOT / 'samples' / 'sample-plan.pdf'


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = SAMPLE.read_bytes()
        cls.summary = render_service.analyze_plan(cls.data, SAMPLE.name)

    def test_analysis_summary(self):
        summary = self.summary
        self.assertEqual(summary['mode'], 'measured')
        self.assertTrue(summary['measured_exact'])
        self.assertTrue(summary['page_binding'])
        self.assertGreaterEqual(summary['floors'], 1)
        self.assertGreater(summary['room_count'], 0)
        self.assertIn(summary['original_style'], render_service.STYLES)

    def test_measured_scene(self):
        scene, meta = render_service.prepare_scene(
            self.data, style=self.summary['original_style'], view='aerial',
            quality='draft', remove_furniture=False, export_glb=True,
        )
        self.assertEqual(meta['mode'], 'measured')
        self.assertEqual(scene['samples'], 32)
        self.assertEqual((scene['resolution_x'], scene['resolution_y']), (960, 600))
        self.assertTrue(scene['export_glb'])
        self.assertEqual(scene['cam']['azim'], 40)
        self.assertEqual(scene['cam']['elev'], 38)
        self.assertGreater(scene['cam']['dist'], 10)
        self.assertGreater(len(scene['model']['measured']['meshes']), 50)

    def test_remove_furniture(self):
        scene, _ = render_service.prepare_scene(
            self.data, style=self.summary['original_style'], view='southeast',
            quality='draft', remove_furniture=True, export_glb=False,
        )
        names = [group.get('name') for group in scene['model']['measured']['meshes']]
        self.assertNotIn('Furniture', names)
        full, _ = render_service.prepare_scene(
            self.data, style=self.summary['original_style'], view='southeast',
            quality='draft', remove_furniture=False, export_glb=False,
        )
        full_names = [group.get('name') for group in full['model']['measured']['meshes']]
        self.assertIn('Furniture', full_names)
        self.assertGreater(len(full_names), len(names))

    def test_style_preview_rebuilds_geometry(self):
        target = 'huizhou' if self.summary['original_style'] != 'huizhou' else 'xinjie'
        scene, meta = render_service.prepare_scene(
            self.data, style=target, view='southeast', quality='draft',
            remove_furniture=True, export_glb=False,
        )
        self.assertEqual(meta['style'], target)
        self.assertEqual(scene['model']['style'], target)
        self.assertIsNone(meta['style_fallback'])

    def test_invalid_options(self):
        with self.assertRaises(render_service.PlanError):
            render_service.prepare_scene(self.data, style='does-not-exist', view='southeast', quality='draft')
        with self.assertRaises(render_service.PlanError):
            render_service.prepare_scene(self.data, style=self.summary['original_style'], view='nope', quality='draft')
        with self.assertRaises(render_service.PlanError):
            render_service.prepare_scene(self.data, style=self.summary['original_style'], view='southeast', quality='ultra')

    def test_invalid_pdf(self):
        with self.assertRaises(render_service.PlanError):
            render_service.analyze_plan(b'not a pdf')


if __name__ == '__main__':
    unittest.main()
