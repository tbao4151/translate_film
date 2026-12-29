from pathlib import Path
import tempfile
import unittest

from video_edit_project import Media, Project


class KeyframeTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'timeline.json'
        self.p = Project(self.path)
        self.clip = self.p.append(self.p.add_video(Media(self.path.with_suffix('.mp4'), 3000)))
        self.assertTrue(hasattr(self.p, 'set_keyframe'), 'No editable keyframes')

    def test_interpolate_clamps_and_rejects_ambiguous_segments(self):
        from video_edit_keyframes import Keyframe, interpolate
        a, b = Keyframe(100, 30, 90, 100), Keyframe(300, 70, 10, 20)
        self.assertEqual(interpolate(a, b, 150), (40, 70, 80))
        self.assertEqual(interpolate(a, b, 0), (30, 90, 100))
        self.assertEqual(interpolate(a, b, 800), (70, 10, 20))
        for end in (a, Keyframe(10, 30, 0, 100)):
            with self.assertRaises(ValueError):
                interpolate(a, end, 100)
        for bad in (True, -1, 101, 25.5):
            with self.assertRaises(ValueError):
                Keyframe(0, bad, 30, 100)

    def test_split_can_add_new_keys_when_all_inherited_keys_are_hidden(self):
        for i in range(64):
            self.p.set_keyframe(self.clip, i*20, i, 10, 75)
        right = self.p.split(self.clip, 1500)
        try:
            self.p.set_keyframe(right, 2000, 25, 25, 0)
        except ValueError as exc:
            self.fail(f'No visible keyframes but inspector cannot add one: {exc}')
        self.assertEqual(self.p.clips[0].pose(1260), (63, 10, 75))
        self.assertEqual(self.p.clips[1].pose(2000), (25, 25, 0))
        self.p.remove_keyframe(right, 2000)
        self.assertEqual(self.p.clips[1].pose(1500), (63, 10, 75))
        self.p.save()
        self.assertEqual(Project(self.path).clips, self.p.clips)

    def test_curves_stay_in_source_time_across_split_save_and_undo(self):
        self.p.set_keyframe(self.clip, 2000, 75, 80, 0)
        self.p.set_keyframe(self.clip, 0, 10, 20, 100)
        self.p.set_keyframe(self.clip, 0, 25, 20, 100)
        self.assertEqual(len(self.p.clips[0].keyframes), 2)
        self.p.split(self.clip, 1000)
        self.p.save()
        r = Project(self.path)
        self.assertEqual(r.clips[1].pose(1000), (50, 50, 50))
        r.remove_keyframe(r.clips[1].id, 2000)
        self.assertEqual(r.clips[1].pose(1000), (25, 20, 100))
        r.undo()
        self.assertEqual(r.clips, self.p.clips)
