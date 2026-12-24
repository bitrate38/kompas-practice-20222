import math
import unittest
from unittest.mock import patch
from plate_builder import make_spec, main, check


class PlateTest(unittest.TestCase):
    def test_blank_and_final(self):
        s = make_spec()
        self.assertEqual(s["blank_volume_mm3"],30000)
        self.assertAlmostEqual(s["area_mm2"],6000 - 36*math.pi)
        self.assertAlmostEqual(s["volume_mm3"],30000 - 180*math.pi)

    def test_centers(self):
        self.assertEqual(make_spec()["hole_centers_mm"],[(-38,-18),(38,-18),(38,18),(-38,18)])

    def test_changed(self):
        s = make_spec(80,50,4,5,10)
        self.assertEqual(s["blank_volume_mm3"],16000)
        self.assertAlmostEqual(s["volume_mm3"],16000 - 100*math.pi)
        self.assertEqual(s["hole_centers_mm"][0],(-30,-15))
        self.assertEqual(s["contour_mm"][0],s["contour_mm"][-1])

    def test_edge(self):
        for margin in (1,3):
            with self.subTest(margin=margin), self.assertRaises(ValueError):
                make_spec(hole_margin=margin)
        make_spec(hole_margin=3.1)

    def test_touching_or_overlapping_holes(self):
        for margin in (27,28,30):
            with self.assertRaises(ValueError):
                make_spec(hole_margin=margin)

    def test_invalid_inputs(self):
        for val in (0,-1,True,math.nan,math.inf,"10"):
            with self.assertRaises(ValueError):
                make_spec(thickness=val)

    def test_geometry_checks(self):
        check([100,60,5],[100,60,5])
        for bad in ([100,60],[100,60,4]):
            with self.assertRaises(ValueError):
                check(bad,[100,60,5])

    @patch("plate_builder.build")
    @patch("builtins.print")
    def test_cli_uses_one_spec(self, log, build):
        self.assertEqual(main(["--kompas","--width","80","--hole-margin","10"]),0)
        self.assertEqual(build.call_args.args[0],make_spec(width=80,hole_margin=10))

    @patch("plate_builder.build")
    @patch("builtins.print")
    def test_reject_before_kompas(self, log, build):
        self.assertEqual(main(["--kompas","--hole-margin","1"]),1)
        build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
