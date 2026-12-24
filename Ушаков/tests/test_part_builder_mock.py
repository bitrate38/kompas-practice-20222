import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.errors import DataError, BuildError
from src.geometry import section_contour
from src.kompas_api import connect, get_part_variables, set_part_variable_and_rebuild
from src.models import Beam, Profile, library_key
from src.part_builder import (
    REQUIRED_LINE_VARS,
    REQUIRED_SPLINE_VARS,
    build_line_template,
    build_section_2d,
    build_spline_part,
)


class PartBuilderMockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ctx = connect(mock=True)
        self.ibeam = Profile(
            id="ibeam_100x200",
            kind="ibeam",
            width_mm=100.0,
            height_mm=200.0,
            thickness_mm=8.0,
            web_thickness_mm=5.0,
        )

    def test_ibeam_contour_closed_12_vertices(self) -> None:
        pts = section_contour(self.ibeam)
        self.assertEqual(len(pts), 13)
        self.assertEqual(pts[0], pts[-1])

    def test_invalid_ibeam_raises_data_error(self) -> None:
        bad = Profile(id="bad", kind="ibeam", width_mm=100, height_mm=10, thickness_mm=6, web_thickness_mm=5)
        with self.assertRaises(DataError):
            section_contour(bad)

    def test_build_2d_and_3d_line_and_variable_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            p2d = build_section_2d(self.ctx, self.ibeam, tmp_dir / "ibeam.cdw", doc_kind="drawing")
            self.assertTrue(p2d.is_file())

            res = build_line_template(self.ctx, self.ibeam, tmp_dir / "ibeam_line.m3d", length_mm=1000.0)
            self.assertTrue(res.path.is_file())
            vars_before = get_part_variables(self.ctx, res.path)
            for key in REQUIRED_LINE_VARS:
                self.assertIn(key, vars_before)
            self.assertEqual(vars_before["length"], 1000.0)

            set_part_variable_and_rebuild(self.ctx, res.path, "length", 725.0)
            vars_after = get_part_variables(self.ctx, res.path)
            self.assertEqual(vars_after["length"], 725.0)

    def test_build_spline_and_library_key(self) -> None:
        beam = Beam(
            id="S1",
            profile_id=self.ibeam.id,
            kind="spline",
            points=((1000, 0, 800), (1500, 100, 1000), (2000, 0, 800)),
        )
        self.assertEqual(library_key(beam), "spline:S1")

        with tempfile.TemporaryDirectory() as tmp:
            res = build_spline_part(self.ctx, self.ibeam, beam, Path(tmp) / "spline.m3d")
            self.assertTrue(res.path.is_file())
            vars_map = get_part_variables(self.ctx, res.path)
            for key in REQUIRED_SPLINE_VARS:
                self.assertIn(key, vars_map)
            self.assertAlmostEqual(vars_map["span"], 1000.0, places=6)


    def test_rect_without_thickness(self):
        profile = Profile("rect_80","rect",80,40)
        beam = Beam("S","rect_80","spline",((0,0,0),(500,10,5),(1000,0,0)))
        with tempfile.TemporaryDirectory() as tmp:
            a = build_line_template(self.ctx,profile,Path(tmp)/"line.m3d")
            b = build_spline_part(self.ctx,profile,beam,Path(tmp)/"spline.m3d")
            for item in (a,b):
                self.assertNotIn("thickness",item.variables)
                self.assertEqual(item.variables["width"],80)

    def test_missing_thickness_for_ibeam(self):
        with self.assertRaises(DataError):
            section_contour(Profile("i","ibeam",100,200))

    def test_no_false_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"beam.m3d"
            build_line_template(self.ctx,self.ibeam,path)
            for name,value in [("length",-1),("width",120),("length",float("nan"))]:
                with self.assertRaises(BuildError):
                    set_part_variable_and_rebuild(self.ctx,path,name,value)
            with self.assertRaises(BuildError):
                build_line_template(self.ctx,self.ibeam,path)
            self.assertEqual(get_part_variables(self.ctx,path)["length"],1000)


if __name__ == "__main__":
    unittest.main()