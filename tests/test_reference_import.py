"""Original numeric fixtures, no external requests."""
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

import reference_import as ref
from site_import import discover, load_selected


class ReferenceTests(TestCase):
    def test_authorized_root_and_shared_link(self):
        page = ''.join(f'<script src="{p}"></script>' for p in [ref.INDEX, ref.POSES, ref.RUNTIME])
        data = {ref.ROOT: page.encode(),
                ref.ROOT + ref.INDEX: b'motion("demo", "rotate", "Demo", "Demo", "tilt", 700)',
                ref.ROOT + ref.POSES: b"duration: 900, easing: 'linear', ...metadata; ['tilt', [[0, 0], [.7, 10], [1, 0]]]",
                ref.ROOT + ref.RUNTIME: b'fixture'}
        revisions = {p: sha256(data[ref.ROOT + p]).hexdigest() for p in ref.REVISIONS}
        with patch.object(ref, 'REVISIONS', revisions):
            for url in [ref.ROOT, ref.ROOT + '#motion=demo']:
                result = discover(url, authorized=True, fetcher=data.__getitem__)
                motion, = load_selected(result, ['demo'])
                self.assertEqual(motion.duration_ms, 900)
                self.assertEqual(motion.native['tracks']['rotation'][1][:2], [.7, 10])
            with self.assertRaisesRegex(ValueError, '未対応'):
                discover(ref.ROOT + '#motion=unknown', authorized=True, fetcher=data.__getitem__)
            data[ref.ROOT + ref.RUNTIME] = b'new version'
            with self.assertRaisesRegex(ValueError, '更新'):
                discover(ref.ROOT, authorized=True, fetcher=data.__getitem__)
