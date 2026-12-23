from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from healthcare_record.study import filter_observations, parameters, source_path


class LongitudinalSourceTests(unittest.TestCase):
    def test_reject_wrong_horizon_and_conflicting_repeat(self):
        with self.assertRaisesRegex(ValueError, "ModelTimeHorizon"):
            filter_observations([[], [], [], []])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            filter_observations([[{"id": "a", "value": True}], [], [{"id": "a", "value": False}]])

    def test_unsupported_edges_fail_closed(self):
        with TemporaryDirectory() as directory:
            altered = Path(directory) / "altered.gnn.md"
            altered.write_text(source_path().read_text().replace("A>o", "A>s"))
            with self.assertRaisesRegex(ValueError, "Connections"):
                parameters(altered)
