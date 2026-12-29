"""Check real plan readback and repeat the same facade under different site constraints."""
from copy import deepcopy
from pathlib import Path

import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'vendor')]
from pdf_site_parser import parse_pdf
from scheme_facade import aperture_zones, facade
from shapely.geometry import box

STYLES = {
    'modern': ('现代乡土', 'RibbonReturn'),
    'xinzhongshi': ('新中式', 'BaySpine'),
    'european': ('欧式', 'Trumeau'),
    'suzhou': ('苏式（园林式）', 'GardenMullion'),
}


def same_wall(style, name, feature, clearance):
    house = box(0, 0, 10, 8)
    limit = box(-1, -clearance, 11, 10)
    entries = [
        dict(outline=list(house.exterior.coords), elevation=0, height=3.2,
             openings=[dict(facade='s', at=[4, 0, 5, .2], type='door', head=2.1)]),
        dict(outline=list(house.exterior.coords), elevation=3.2, height=3.2,
             openings=[dict(facade='s', at=[x, 0, x+3, .2], type='window', sill=.45,
                            head=2.5) for x in (1, 5.2)]),
    ]
    original = deepcopy(entries)
    protected = aperture_zones(entries)
    seen = set()

    class Probe:
        def prism(self, kind, material, shape, z, h):
            seen.add(kind)
            assert limit.covers(shape) and shape.intersection(house).area < 1e-7, kind
            for aperture, low, high in protected:
                if min(h, high) > max(z, low)+.0001:
                    assert aperture.intersection(shape).area < 1e-7, kind

    facade(Probe(), entries, house, limit, style, [], 6.4, {'name': name})
    assert entries == original
    assert (feature in seen) == (clearance > .30), (style, clearance, seen)



class FacadeTests(unittest.TestCase):
    def test_clearances(self):
        for style, (name, feature) in STYLES.items():
            for clearance in (.11, .47, 1.6):
                with self.subTest(style=style, setback=clearance):
                    same_wall(style, name, feature, clearance)

    def test_preview(self):
        data = (ROOT/'samples'/'sample-plan.pdf').read_bytes()
        for style, feature in [('modern','RibbonBrow'), ('european','Entablature'), ('suzhou','GardenBeam')]:
            with self.subTest(style=style):
                model = parse_pdf(data, preview_style=style)
                self.assertTrue(model['page_binding'] and model['measured']['exact'])
                self.assertIn(feature, {m['name'] for m in model['measured']['meshes'] if m['f']})

    def test_no_house_from_empty_or_text_only_pdf(self):
        import pymupdf
        for words in ('', 'Cover page'):
            with self.subTest(words=words), pymupdf.open() as doc:
                page = doc.new_page()
                if words:
                    page.insert_text((72, 72), words)
                with self.assertRaisesRegex(ValueError, '建筑轮廓'):
                    parse_pdf(doc.tobytes())
