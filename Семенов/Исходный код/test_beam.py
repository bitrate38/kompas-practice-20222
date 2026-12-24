import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from beam import dimensions, build, body_sizes, verify_sizes, verify_edges


class BeamTest(unittest.TestCase):
    def test_defaults(self):
        spec = dimensions()
        self.assertEqual(spec['volume_mm3'], 3_200_000)
        self.assertEqual(spec['contour_mm'], [(-40,-20),(40,-20),(40,20),(-40,20),(-40,-20)])

    def test_custom(self):
        self.assertEqual(dimensions(60,30,725)['volume_mm3'], 1_305_000)

    def test_invalid(self):
        for bad in (0,-1,True,math.inf,math.nan,1e12):
            with self.assertRaises(ValueError):
                dimensions(length=bad)

    def setUp(self):
        # Имитатор только для проверки порядка вызовов. Реальные документы он не создаёт.
        for name in ('annotate', 'check_files'):
            stub = patch('beam.' + name)
            stub.start()
            self.addCleanup(stub.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Mock()
        api = SimpleNamespace(**{name: lambda obj: obj for name in (
            'ksBody', 'ksDocumentParam', 'ksDocument2D', 'ksDocument3D', 'ksEntity', 'ksPart',
            'ksSketchDefinition', 'ksBaseExtrusionDefinition')})
        self.ctx = (self.app, api, SimpleNamespace(ko_DocumentParam=35),
                    SimpleNamespace(pTop_Part=-1, o3d_planeXOY=1, o3d_sketch=5,
                                    o3d_baseExtrusion=24, dtNormal=0, etBlind=0))
        self.doc2, self.doc3 = self.app.Document2D(), self.app.Document3D()
        body = self.doc3.GetPart().GetMainBody()
        body.GetGabarit.return_value = (True,-40.,-20.,0.,40.,20.,725.)
        self.sketch, self.feature = Mock(), Mock()
        self.doc3.GetPart().NewEntity.side_effect = [self.sketch, self.feature]
        self.editor = self.sketch.GetDefinition().BeginEdit()
        self.doc2.ksSaveDocument.side_effect = lambda p: Path(p).write_bytes(b'test')
        self.doc3.SaveAs.side_effect = lambda p: Path(p).write_bytes(b'test')

    def test_com_sequence_mock(self):
        spec = dimensions(length=725)
        build(self.ctx, spec, self.tmp.name)
        self.assertEqual(self.app.GetParamStruct().type, 3)
        self.doc3.Create.assert_called_once_with(False, True)
        pts = spec['contour_mm']
        lines = [call(*a,*b,1) for a,b in zip(pts,pts[1:])]
        for doc in (self.doc2,self.editor):
            self.assertEqual(doc.ksLineSeg.call_args_list, lines)
        self.feature.GetDefinition().SetSideParam.assert_called_once_with(True,0,725,0.,False)
        self.feature.Create.assert_called_once()
        with self.assertRaises(FileExistsError):
            build(self.ctx,spec,self.tmp.name)

    def test_close_after_error_mock(self):
        self.editor.ksLineSeg.return_value = 0
        with self.assertRaises(RuntimeError):
            build(self.ctx, dimensions(), self.tmp.name)
        self.sketch.GetDefinition().EndEdit.assert_called_once()
        self.doc3.SaveAs.assert_not_called()

    def test_no_file_mock(self):
        self.doc3.SaveAs.side_effect = lambda p: True
        with self.assertRaises(RuntimeError):
            build(self.ctx, dimensions(), self.tmp.name)

    def test_sizes_mock(self):
        actual = body_sizes(self.ctx[1], self.doc3.GetPart())
        self.assertEqual(actual, (80.,40.,725.))
        verify_sizes(actual, dimensions(length=725))
        with self.assertRaises(ValueError):
            verify_sizes(actual, dimensions(length=1000))

    def test_bad_reply_mock(self):
        body = self.doc3.GetPart().GetMainBody()
        for bad in (None, (False,0,0,0,1,1,1), (True,0,0)):
            body.GetGabarit.return_value = bad
            with self.assertRaises(RuntimeError):
                body_sizes(self.ctx[1], self.doc3.GetPart())

    def test_fragment_edges(self):
        pts = dimensions()['contour_mm']
        edges = list(zip(pts[1:], pts))
        verify_edges(edges[::-1], pts)
        for bad in (edges[:-1], edges + edges[:1], edges[:3] + edges[:1]):
            with self.assertRaises((ValueError, RuntimeError)):
                verify_edges(bad, pts)
