import unittest
from pathlib import Path
from unittest.mock import patch

import assemble


class AssemblyTest(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(start="00:00", shot="a", caption="Один"),
                     dict(start="00:10", shot="b", caption="Два")]
        self.texts = {k: dict(en=k, de=k, **{"zh-Hans": k}) for k in ("a", "b")}

    def test_offset_once(self):
        cues = list(assemble.timing(self.rows, self.texts, 45000, 65000))
        self.assertEqual([(c["start"], c["end"]) for c in cues],
                         [(45000, 55000), (55000, 65000)])
        self.assertEqual(assemble.stamp(3600012), "01:00:00,012")

    def test_invalid_slots(self):
        for value in ("00:00", "00:20", "01:01", "00:61"):
            self.rows[1]["start"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                list(assemble.timing(self.rows, self.texts, 0, 20000))

    def test_missing_translation(self):
        with self.assertRaises(ValueError):
            assemble.translations([dict(shot="a", en="Hi", de="Hallo")])
        with self.assertRaises(ValueError):
            list(assemble.timing(self.rows, {}, 0, 20000))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            assemble.translations([dict(shot="a", **self.texts["a"])] * 2)

    @patch("assemble.frame_count", return_value=1080)
    def test_missing_take(self, _):
        with self.assertRaises(FileNotFoundError):
            assemble.plan(Path("."), Path("missing-audio"), "opening")

    @patch("assemble.subprocess.check_output")
    def test_never_truncate(self, command):
        command.return_value = bytes([1]) * 96000
        with self.assertRaises(ValueError):
            assemble.speech(Path("long.wav"), 500)
        command.return_value = bytes(96000)
        with self.assertRaises(ValueError):
            assemble.speech(Path("silent.wav"), 2000)


if __name__ == "__main__":
    unittest.main()
