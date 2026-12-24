"""HTTP API tests for the standalone render service."""
from __future__ import annotations

import io
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as server

SAMPLE = ROOT / 'samples' / 'sample-plan.pdf'


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.app.config.update(TESTING=True)
        cls.client = server.app.test_client()
        cls.pdf = SAMPLE.read_bytes()

    def test_index(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        text = response.get_data(as_text=True)
        self.assertIn('农房平面图转效果图', text)
        self.assertIn('Blender Cycles', text)
        self.assertIn("default-src 'self'", response.headers.get('Content-Security-Policy', ''))
        response.close()

    def test_health_lists_ui_options(self):
        response = self.client.get('/api/health')
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['service'], 'farmhouse-plan-to-render')
        self.assertEqual(len(payload['styles']), 8)
        self.assertEqual(len(payload['views']), 5)
        self.assertEqual(len(payload['qualities']), 3)
        self.assertIn('blender', payload)
        self.assertTrue(payload['sample_available'])

    def test_sample_and_analyze(self):
        sample = self.client.get('/api/sample')
        self.assertEqual(sample.status_code, 200)
        self.assertEqual(sample.mimetype, 'application/pdf')
        sample.close()
        response = self.client.post(
            '/api/analyze',
            data={'file': (io.BytesIO(self.pdf), 'sample-plan.pdf')},
            content_type='multipart/form-data',
        )
        self.assertEqual(response.status_code, 200)
        summary = response.get_json()['summary']
        self.assertTrue(summary['measured_exact'])
        self.assertGreater(summary['room_count'], 0)
        self.assertIn(summary['original_style'], ('suzhou', 'xinjie', 'huizhou', 'minnan', 'modern', 'zhedong', 'european', 'xinzhongshi'))

    def test_analyze_errors(self):
        missing = self.client.post('/api/analyze', data={}, content_type='multipart/form-data')
        self.assertEqual(missing.status_code, 400)
        bad = self.client.post(
            '/api/analyze',
            data={'file': (io.BytesIO(b'not a pdf'), 'bad.pdf')},
            content_type='multipart/form-data',
        )
        self.assertEqual(bad.status_code, 422)
        self.assertIn('error', bad.get_json())

    def test_model_geometry(self):
        response = self.client.post(
            '/api/model',
            data={'file': (io.BytesIO(self.pdf), 'sample-plan.pdf')},
            content_type='multipart/form-data',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload['page_binding'])
        self.assertTrue(payload['measured']['exact'])
        self.assertGreater(len(payload['measured']['meshes']), 50)

    def test_model_geometry_style_preview(self):
        response = self.client.post(
            '/api/model',
            data={'file': (io.BytesIO(self.pdf), 'sample-plan.pdf'), 'preview_style': 'huizhou'},
            content_type='multipart/form-data',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['style_key'], 'huizhou')
        self.assertTrue(payload['style_preview'])

    def test_bad_status_and_file_names(self):
        self.assertEqual(self.client.get('/api/render/status/not-a-job').status_code, 404)
        self.assertEqual(self.client.get('/renders/not-a-file.png').status_code, 404)

    @unittest.skipUnless(os.environ.get('RUN_BLENDER_TESTS') == '1', 'set RUN_BLENDER_TESTS=1 to run Blender integration')
    def test_blender_draft_render(self):
        response = self.client.post(
            '/api/render',
            data={
                'file': (io.BytesIO(self.pdf), 'sample-plan.pdf'),
                'style': 'suzhou', 'view': 'southeast', 'quality': 'draft',
                'remove_furniture': '1', 'export_glb': '0',
            },
            content_type='multipart/form-data',
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        job_id = payload['job_id']
        status = None
        for _ in range(90):
            time.sleep(1)
            status = self.client.get(f'/api/render/status/{job_id}').get_json()
            if status.get('status') in ('done', 'failed'):
                break
        self.assertEqual(status.get('status'), 'done', status)
        self.assertTrue(status.get('url'))
        self.assertIsNone(status.get('glb_url'))
        image = self.client.get(status['url'])
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.mimetype, 'image/png')
        self.assertGreater(len(image.data), 20_000)
        image.close()
        for suffix in ('.png', '.glb'):
            path = server.RENDER_DIR / f'{job_id}{suffix}'
            if path.exists():
                path.unlink()


if __name__ == '__main__':
    unittest.main()
