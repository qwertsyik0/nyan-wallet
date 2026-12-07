import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("installer",Path(__file__).resolve().parents[1]/"tools/install_final_lavka.py")
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)


class Installation(unittest.TestCase):
    def test_registration_is_additive_and_idempotent(self):
        source='from . import backend_app\n# custom root feature\nx = 12\n'
        result=installer.patch_init(source)
        self.assertTrue(result.startswith(source))
        self.assertEqual(installer.patch_init(result),result)
        self.assertIn('NYAN_RESTORE_SCHEMA_ONLY',result)

    def test_index_preserves_custom_frontend(self):
        source='<html><body><p>custom</p><script src="mine.js"></script></body></html>'
        result=installer.patch_index(source)
        self.assertIn('<p>custom</p>',result);self.assertIn('mine.js',result)
        self.assertEqual(installer.patch_index(result),result)

    def test_failed_health_restores_all_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'server').mkdir();init=root/'server/__init__.py';init.write_text('from . import backend_app\n')
            index=root/'index.html';index.write_text('<html><body>original</body></html>')
            with patch.object(installer,'command'),patch.object(installer,'healthy',side_effect=RuntimeError('test')):
                with self.assertRaises(RuntimeError):installer.install(root,{'server/final_lavka.py':b'# test module'},True)
            self.assertEqual(init.read_text(),'from . import backend_app\n');self.assertEqual(index.read_text(),'<html><body>original</body></html>')
            self.assertFalse((root/'server/final_lavka.py').exists())

    def test_local_feature_edits_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'server').mkdir();(root/'server/__init__.py').write_text('from . import backend_app\n')
            (root/'index.html').write_text('<body></body>');(root/'server/final_lavka.py').write_text('# custom')
            with self.assertRaises(RuntimeError):installer.install(root,{'server/final_lavka.py':b'# other'},False)
            self.assertEqual((root/'server/final_lavka.py').read_text(),'# custom')


if __name__=='__main__':unittest.main()
