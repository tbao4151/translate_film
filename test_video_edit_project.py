from dataclasses import FrozenInstanceError
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from video_edit_project import EffectBlock, Media, Project


class LayerTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'timeline.json'
        self.p = Project(self.path)
        self.video = self.p.add_video(Media(self.path.with_suffix('.mp4'), 2000))
        self.main = self.p.append(self.video)

    def layer(self, start=0):
        self.assertTrue(hasattr(self.p, 'add_track'), 'Missing layer placement')
        return self.p.add_track(self.video, start)

    def test_caption_copies_follow_repeated_cuts_not_overlays(self):
        p = self.p
        p.trim(self.main, 500, 1500)
        p.split(self.main, 950)
        other = p.append(self.video)
        p.set_speed(other, 200, 200)
        self.layer(250)
        srt = self.path.with_suffix('.srt')
        srt.write_text('1\n0.2 --> 0.8\nChào!\n\n2\n0.9 --> 1.2\nTiếng Việt\n\n3\n1.6 --> 2\nHết.', 'utf-8')
        original = srt.read_bytes()
        self.assertTrue(hasattr(p, 'import_captions'))
        p.import_captions(self.path.with_suffix('.mp4'), srt)
        self.assertEqual([(c.start_ms, c.end_ms, c.text, c.partial) for c in p.captions], [
            (0, 300, 'Chào!', True), (400, 700, 'Tiếng Việt', False), (1100, 1400, 'Chào!', False),
            (1450, 1600, 'Tiếng Việt', False), (1800, 2000, 'Hết.', False)])
        self.assertEqual(len({c.id for c in p.captions}), 5)
        before = p.captions
        key = before[0].id
        p.update_caption(key, 100, 320, 'Chào bạn nhé!')
        self.assertEqual((p.captions[0].id, p.captions[0].partial), (key, False))
        self.assertEqual(p.captions[2].text, 'Chào!')
        p.save()
        self.assertEqual(Project(self.path).captions, p.captions)
        self.assertEqual(srt.read_bytes(), original)
        p.undo()
        self.assertEqual(p.captions, before)
        p.undo()
        self.assertEqual(p.captions, ())

    def test_caption_ramp_and_transition_switch_at_halfway(self):
        p = self.p
        p.set_speed(self.main, 50, 150)
        p.set_transition(p.append(self.video), 'fade', 400)
        srt = self.path.with_suffix('.srt')
        srt.write_text('1\n0 --> 0.3\nMột\n\n2\n0.75 --> 2\nHai', 'utf-8')
        self.assertTrue(hasattr(p, 'import_captions'))
        p.import_captions(self.path.with_suffix('.mp4'), srt)
        self.assertEqual([(c.start_ms, c.end_ms) for c in p.captions[1:]], [(1000, 1800), (1800, 1900), (2350, 3600)])
        before = p.captions
        p.set_speed(self.main, 100, 100)
        self.assertEqual(p.captions, before)
        p.remove_caption(before[1].id)
        self.assertEqual(len(p.captions), 3)
        p.undo()
        self.assertEqual(p.captions, before)

    def test_caption_invalid_edits_and_failed_import_preserve_copy_and_history(self):
        p = self.p
        self.assertTrue(hasattr(p, 'add_caption'))
        key = p.add_caption(100, 500, 'Xin chào')
        before = p.captions
        p.add_caption(600, 950, 'Câu hai')
        for a, b, text in [(True, 110, 'a'), (100, 0, 'b'), (0, 601, 'c'), (10, 50, '  '), (5, 10, None)]:
            with self.assertRaises(ValueError):
                p.update_caption(key, a, b, text)
        srt = self.path.with_suffix('.srt')
        srt.write_text('1\n5 --> 9\nNgoài', 'utf-8')
        with self.assertRaises(ValueError):
            p.import_captions(self.path.with_suffix('.mp4'), srt)
        p.save()
        data = json.loads(self.path.read_text('utf-8'))
        self.assertEqual(data['version'], 9)
        data['captions'][0]['id'] = self.main
        self.path.write_text(json.dumps(data), 'utf-8')
        with self.assertRaises(ValueError):
            Project(self.path)
        p.undo()
        self.assertEqual(p.captions, before)

    def test_layers_overlap_without_rippling_and_survive_roundtrip(self):
        a, b = self.layer(500), self.layer()
        self.p.trim(a, 100, 1200)
        self.assertEqual(self.p.duration_ms, 2000)
        self.p.move_clip(b, 2, 900)
        self.assertEqual(self.p.duration_ms, 2900)
        self.assertEqual([(s, c.track_index, c.id) for s, c in self.p.placements()],
                         [(0, 0, self.main), (600, 1, a), (900, 2, b)])
        self.p.save()
        self.assertEqual(Project(self.path).clips, self.p.clips)
        self.assertTrue(self.p.undo())
        self.assertEqual(self.p.duration_ms, 2000)

    def test_mix_follows_track_and_clip_separately_after_move_split_save_undo(self):
        a = self.layer(100)
        self.assertTrue(hasattr(self.p, 'set_audio'))
        self.p.set_audio(a, 80, False, 125, True)
        right = self.p.split(a, 500)
        self.p.move_clip(right, 2)
        self.p.save()
        opened = Project(self.path)
        self.assertEqual(opened.clips[-1].audio.gain, 80)
        self.assertEqual(opened.mixer[1].gain, 125)
        self.assertTrue(opened.mixer[1].muted)
        self.assertFalse(opened.mixer[2].muted)
        for values in [(True, False, 100, False), (1, 0, 100, False), (100, True, -1, True),
                       (201, True, 100, False), (1, False, 10.5, True)]:
            with self.assertRaises(ValueError):
                opened.set_audio(a, *values)
        self.assertFalse(opened.undo())
        for _ in range(3):
            self.p.undo()
        self.assertEqual(self.p.clips[-1].audio.gain, 100)
        self.assertFalse(self.p.mixer[1].muted)
        data = json.loads(self.path.read_text('utf-8'))
        data['mixer'][1]['gain'] = '200'
        self.path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError):
            Project(self.path)

    def test_v5_reopens_without_suddenly_unmuting_overlay_audio(self):
        self.layer()
        self.p.save()
        data = json.loads(self.path.read_text('utf-8'))
        data['version'] = 5
        data.pop('mixer', None)
        for clip in data['clips']:
            clip.pop('audio', None)
        self.path.write_text(json.dumps(data), encoding='utf-8')
        opened = Project(self.path)
        self.assertTrue(hasattr(opened.clips[-1], 'audio'))
        self.assertTrue(opened.clips[-1].audio.muted)
        self.assertFalse(opened.clips[0].audio.muted)

    def test_transitions_ripple_only_v1_and_reject_impossible_joins_atomically(self):
        b = self.p.append(self.video)
        c = self.p.append(self.video)
        layer = self.layer(800)
        self.assertTrue(hasattr(self.p, 'set_transition'))
        self.p.set_transition(b, 'fade', 600)
        self.p.set_transition(c, 'wipeleft', 500)
        self.assertEqual([s for s, _ in self.p.placements()], [0, 1400, 2900, 800])
        self.assertEqual(self.p.duration_ms, 4900)
        self.p.save()
        self.assertEqual(Project(self.path).clips, self.p.clips)
        before = self.p.clips
        for target, kind, ms in [(self.main, 'fade', 200), (layer, 'fade', 200), (b, 'fade', True),
                                 (b, 'fade', -1), (b, 'wipeleft', 1600), (b, 'other', 200)]:
            with self.assertRaises(ValueError):
                self.p.set_transition(target, kind, ms)
        for edit in (lambda: self.p.move(b, 0), lambda: self.p.split(b, 500),
                     lambda: self.p.trim(b, 0, 800), lambda: self.p.move_clip(b, 3)):
            with self.assertRaises(ValueError):
                edit()
        self.assertEqual(self.p.clips, before)
        self.p.split(b, 1100)
        self.assertEqual(self.p.duration_ms, 4900)
        self.p.undo()
        self.p.undo()
        self.assertEqual(self.p.duration_ms, 5400)

    def test_speed_ramp_inverse_survives_trim_split_keyframes_and_save(self):
        self.assertTrue(hasattr(self.p, 'set_speed'))
        self.p.set_speed(self.main, 50, 150)
        c = self.p.clips[0]
        self.assertEqual(c.duration_ms, 2000)
        self.assertEqual(c.source_at(1000), 750)
        self.assertEqual(c.elapsed_at(750), 1000)
        self.p.set_keyframe(self.main, 750, 30, 50, 100)
        self.p.split(self.main, 750)
        self.assertEqual([c.duration_ms for c in self.p.clips], [1000, 1000])
        self.assertEqual(self.p.clips[1].source_at(500), 1312)
        self.p.save()
        self.assertEqual(Project(self.path).clips, self.p.clips)
        a = self.layer(500)
        self.p.set_speed(a, 200, 200)
        self.p.trim(a, 400, 2000)
        self.assertEqual((self.p.clips[-1].start_ms, self.p.clips[-1].duration_ms), (700, 800))
        for invalid in [0, 24, 401, 1.5, True]:
            with self.assertRaises(ValueError):
                self.p.set_speed(a, 100, invalid)
        self.p.undo()
        self.assertEqual(self.p.clips[-1].duration_ms, 1000)

    def test_speed_keeps_fixed_lanes_and_transition_duration(self):
        b = self.p.append(self.video)
        layer = self.layer(2700)
        self.p.set_transition(b, 'fade', 500)
        self.assertTrue(hasattr(self.p, 'set_speed'))
        self.p.set_speed(self.main, 50, 50)
        self.assertEqual([s for s, c in self.p.placements()], [0, 3500, 2700])
        with self.assertRaises(ValueError):
            self.p.set_speed(b, 400, 400)
        self.p.trim(layer, 500, 1500)
        self.p.set_speed(layer, 150, 50)
        self.p.trim(layer, 200, 1600)
        c = self.p.clips[-1]
        self.assertEqual((c.start_ms, c.duration_ms), (3000, 1400))
        self.assertEqual([c.source_at(ms) for ms in (0, 200, 700, 1200, 1400)], [200, 500, 1125, 1500, 1600])
        self.p.split(layer, 1125)
        self.assertEqual(self.p.clips[-1].start_ms, 3700)
        self.p.save()
        data = json.loads(self.path.read_text('utf-8'))
        self.assertEqual(data['version'], 8)
        data['clips'][-1]['speed']['end'] = 500
        self.path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError):
            Project(self.path)

    def test_split_move_and_delete_are_atomic(self):
        a = self.layer(200)
        b = self.p.split(a, 500)
        before = self.p.clips
        self.assertEqual(before[-1].start_ms, 700)
        for lane, start in ((True, 0), (-1, 0), (8, 0), (2, -1), (1, 699), (2, 2**31)):
            with self.subTest(lane=lane, start=start), self.assertRaises(ValueError):
                self.p.move_clip(b, lane, start)
        self.p.move_clip(b, 0)
        self.assertEqual([c.id for c in self.p.clips], [self.main, b, a])
        self.p.undo()
        self.assertEqual(self.p.clips, before)
        self.p.remove_clip(a)
        self.assertEqual(self.p.clips[-1].start_ms, 700)
        self.p.undo()
        self.p.undo()
        self.assertEqual(len(self.p.clips), 2)

    def test_reject_invalid_layer_manifests(self):
        a = self.layer()
        self.p.split(a, 500)
        self.p.save()
        data = json.loads(self.path.read_text('utf-8'))
        for key, bad in [('track_index', 9), ('track_index', False), ('start_ms', 499),
                         ('start_ms', -1), ('start_ms', 2**31), ('id', a)]:
            with self.subTest(key=key, bad=bad):
                payload = {**data, 'clips': data['clips'][:-1] + [{**data['clips'][-1], key: bad}]}
                self.path.write_text(json.dumps(payload), encoding='utf-8')
                with self.assertRaises(ValueError):
                    Project(self.path)


class TimedEffectTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.manifest = Path(folder) / 'timeline.json'
        self.project = Project(self.manifest)

    def test_add_exposes_an_immutable_block_with_full_strength_by_default(self):
        identifier = self.project.add_effect(100, 300, 'mono')
        self.assertIsInstance(identifier, str)
        self.assertTrue(identifier)
        block = EffectBlock(identifier, 100, 300, 'mono')
        self.assertEqual(block.strength, 100)
        self.assertEqual(self.project.effects, (block,))
        with self.assertRaises(FrozenInstanceError):
            self.project.effects[0].start_ms = 50

    def test_single_lane_allows_touching_blocks_and_rejects_overlap(self):
        project = self.project
        later = project.add_effect(200, 300, 'blur', 0)
        earlier = project.add_effect(0, 200, 'cool', 38)
        self.assertEqual([block.id for block in project.effects], [earlier, later])
        for args in ((190, 210, 'warm'), (210, 299, 'mono'), (0, 300, 'mono')):
            with self.subTest(args=args), self.assertRaises(ValueError):
                project.add_effect(*args)
        with self.assertRaises(ValueError):
            project.update_effect(later, 199, 350, 'blur', 0)
        self.assertEqual([(b.start_ms, b.end_ms, b.strength) for b in project.effects],
                         [(0, 200, 38), (200, 300, 0)])

    def test_invalid_block_attributes_leave_history_empty(self):
        for args in ((-1, 100, 'mono'), (100, 100, 'mono'), (100, 99, 'mono'),
                     (False, 100, 'mono'), (0, True, 'mono'), (0, 100.0, 'mono'),
                     (0, 100, 'none'), (0, 100, 'unknown'), (0, 100, 'blur', -1),
                     (0, 100, 'blur', 101), (0, 100, 'blur', True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.project.add_effect(*args)
        self.assertEqual(self.project.effects, ())
        self.assertFalse(self.project.undo())

    def test_absolute_effect_times_are_limited_to_signed_32_bit_milliseconds(self):
        max_end = 2**31 - 1
        project = self.project
        identifier = project.add_effect(max_end - 1, max_end, 'mono')
        with self.assertRaises(ValueError):
            project.add_effect(max_end, max_end + 1, 'mono')
        with self.assertRaises(ValueError):
            project.update_effect(identifier, max_end - 1, max_end + 1, 'mono')
        project.save()
        self.assertEqual(Project(self.manifest).effects[0].end_ms, max_end)
        data = json.loads(self.manifest.read_text(encoding='utf-8'))
        data['effects'][0]['end_ms'] = max_end + 1
        self._assert_invalid_manifest(data)

    def test_undo_restores_remove_update_and_add_one_edit_at_a_time(self):
        project = self.project
        identifier = project.add_effect(100, 200, 'mono')
        original = project.effects
        project.update_effect(identifier, 0, 350, 'blur', 25)
        project.update_effect(identifier, 0, 350, 'blur', 25)
        with self.assertRaises(ValueError):
            project.update_effect(identifier, False, 350, 'blur', 25)
        updated = project.effects
        self.assertEqual(updated, (EffectBlock(identifier, 0, 350, 'blur', 25),))
        project.remove_effect(identifier)
        with self.assertRaises(ValueError):
            project.remove_effect(identifier)
        with self.assertRaises(ValueError):
            project.update_effect(identifier, 0, 350, 'blur', 25)
        self.assertEqual(project.effects, ())
        self.assertTrue(project.undo())
        self.assertEqual(project.effects, updated)
        self.assertTrue(project.undo())
        self.assertEqual(project.effects, original)
        self.assertTrue(project.undo())
        self.assertEqual(project.effects, ())
        self.assertFalse(project.undo())

    def test_clip_edits_keep_absolute_blocks_past_the_new_end(self):
        project = self.project
        media = project.add_video(Media(self.manifest.with_suffix('.mp4'), 1000))
        left = project.append(media)
        right = project.append(media)
        identifier = project.add_effect(1300, 1750, 'warm', 65)
        original = project.effects
        project.split(left, 100)
        project.move(right, 0)
        project.trim(right, 0, 200)
        self.assertEqual(project.duration_ms, 1200)
        self.assertEqual(project.effects, original)
        self.assertTrue(project.undo())
        self.assertEqual(project.duration_ms, 2000)
        self.assertEqual(project.effects, original)
        project.trim(right, 0, 200)
        project.update_effect(identifier, 1100, 1400, 'warm', 65)
        self.assertEqual((project.effects[0].start_ms, project.effects[0].end_ms), (1100, 1400))

    def test_v4_round_trip_preserves_both_types_of_effect_and_out_of_bounds_end(self):
        project = self.project
        clip = project.append(project.add_video(Media(self.manifest.with_suffix('.mp4'), 1000)))
        project.set_effect(clip, 'cool', 37)
        identifier = project.add_effect(250, 800, 'warm', 65)
        project.trim(clip, 0, 500)
        project.save()
        data = json.loads(self.manifest.read_text(encoding='utf-8'))
        self.assertEqual(data['version'], 4)
        self.assertEqual(data['effects'], [
            {'id': identifier, 'start_ms': 250, 'end_ms': 800, 'effect': 'warm', 'strength': 65},
        ])
        reopened = Project(self.manifest)
        self.assertEqual(reopened.effects, (EffectBlock(identifier, 250, 800, 'warm', 65),))
        self.assertEqual((reopened.clips[0].effect, reopened.clips[0].effect_strength), ('cool', 37))
        self.assertEqual(reopened.duration_ms, 500)
        self.assertFalse(reopened.undo())

    def test_v1_to_v3_open_without_blocks_and_preserve_clip_effects_on_resave(self):
        media = {'a': {'path': str(self.manifest.with_suffix('.mp4')), 'duration_ms': 1000}}
        clip = {'id': 'b', 'media_id': 'a', 'in_ms': 0, 'out_ms': 1000}
        legacy_fields = (({}, ('none', 100)), ({'effect': 'mono'}, ('mono', 100)),
                         ({'effect': 'blur', 'effect_strength': 37}, ('blur', 37)))
        for version, (fields, expected) in enumerate(legacy_fields, 1):
            with self.subTest(version=version):
                self.manifest.write_text(json.dumps({
                    'version': version, 'media': media, 'clips': [{**clip, **fields}],
                }), encoding='utf-8')
                project = Project(self.manifest)
                self.assertEqual(project.effects, ())
                project.save()
                reopened = Project(self.manifest)
                self.assertEqual(json.loads(self.manifest.read_text(encoding='utf-8'))['version'], 4)
                self.assertEqual(reopened.effects, ())
                self.assertEqual((reopened.clips[0].effect, reopened.clips[0].effect_strength), expected)

    def test_v4_rejects_invalid_block_data_without_changing_manifest(self):
        base = {'version': 4, 'media': {'a': {'path': str(self.manifest.with_suffix('.mp4')),
                                            'duration_ms': 1000}},
                'clips': [{'id': 'b', 'media_id': 'a', 'in_ms': 0, 'out_ms': 1000}]}
        block = {'id': 'c', 'start_ms': 100, 'end_ms': 200, 'effect': 'blur'}
        adjacent = {**block, 'id': 'd', 'start_ms': 200, 'end_ms': 300, 'strength': 5}
        self.manifest.write_text(json.dumps({**base, 'effects': [adjacent, block]}), encoding='utf-8')
        self.assertEqual([(b.id, b.strength) for b in Project(self.manifest).effects], [('c', 100), ('d', 5)])
        invalid_lanes = (None, {}, [None], [{**block, 'id': ' '}], [{**block, 'id': 'a'}],
                         [{**block, 'id': 'b'}], [{**block, 'start_ms': True}],
                         [{**block, 'end_ms': 100}], [{**block, 'effect': 'none'}],
                         [{**block, 'strength': 101}], [block, {**block, 'id': 'd', 'start_ms': 199}],
                         [block, {**block, 'start_ms': 200, 'end_ms': 300}])
        for effects in invalid_lanes:
            with self.subTest(effects=effects):
                self._assert_invalid_manifest({**base, 'effects': effects})
        self._assert_invalid_manifest(base)

    def _assert_invalid_manifest(self, data):
        payload = json.dumps(data)
        self.manifest.write_text(payload, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'timeline'):
            Project(self.manifest)
        self.assertEqual(self.manifest.read_text(encoding='utf-8'), payload)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Cần FFmpeg và FFprobe.')
class VideoTimelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assets = tempfile.TemporaryDirectory()
        cls.addClassCleanup(assets.cleanup)
        cls.first = Path(assets.name) / 'Cảnh đầu.mp4'
        cls.second = Path(assets.name) / 'Cảnh sau.mp4'
        for path, color, duration in [(cls.first, 'blue', 3), (cls.second, 'red', 2)]:
            subprocess.run(
                ['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                 f'color={color}:s=64x48:r=25:d={duration}', '-c:v', 'mpeg4', str(path)],
                check=True, capture_output=True, timeout=15,
            )

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.manifest = Path(folder) / 'revision' / 'video-edit' / 'timeline.json'

    def test_appending_two_local_assets_keeps_sources_and_project_directory_untouched(self):
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (self.first, self.second)]
        project = Project(self.manifest)
        self.assertEqual((project.media, tuple(project.clips), project.duration_ms), ({}, (), 0))
        first = project.import_video(self.first)
        second = project.import_video(self.second)
        left = project.append(first)
        right = project.append(second)
        self.assertEqual(len({first, second, left, right}), 4)
        self.assertEqual(project.media[first].path, self.first.resolve())
        self.assertEqual(project.media[second].path, self.second.resolve())
        self.assertEqual([project.media[k].duration_ms for k in (first, second)], [3000, 2000])
        self.assertEqual([(c.id, c.media_id, c.in_ms, c.out_ms) for c in project.clips],
                         [(left, first, 0, 3000), (right, second, 0, 2000)])
        self.assertEqual(project.duration_ms, 5000)
        self.assertFalse(self.manifest.parent.parent.exists())
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in (self.first, self.second)], before)

    def test_import_rejects_missing_paths_directories_urls_audio_and_playlists(self):
        root = self.manifest.parents[2]
        audio = root / 'audio-only.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc',
                        '-t', '0.2', '-c:a', 'aac', str(audio)],
                       check=True, capture_output=True, timeout=15)
        playlist = root / 'playlist.mp4'
        shutil.copyfile(self.first, root / 'video.mp4')
        playlist.write_text('ffconcat version 1.0\nfile video.mp4\nduration 3.0\n', encoding='utf-8')
        project = Project(self.manifest)
        for invalid in (root, 'https://example.invalid/video.mp4', audio, playlist):
            with self.subTest(invalid=invalid), self.assertRaisesRegex((OSError, ValueError), 'video'):
                project.import_video(invalid)
        with self.assertRaisesRegex(OSError, 'video'):
            project.import_video(root / 'missing.mp4')
        self.assertEqual(project.media, {})
        self.assertFalse(project.undo())
        self.assertFalse(self.manifest.parent.exists())

    def test_split_uses_source_time_and_keeps_the_left_id(self):
        project = Project(self.manifest)
        media = project.import_video(self.first)
        clip = project.append(media)
        project.trim(clip, 650, 2500)
        right = project.split(clip, 1600)
        self.assertEqual([(c.id, c.media_id, c.in_ms, c.out_ms) for c in project.clips],
                         [(clip, media, 650, 1600), (right, media, 1600, 2500)])
        self.assertNotIn(right, (media, clip))
        self.assertEqual(project.duration_ms, 1850)

    def test_move_uses_final_index_and_can_move_in_either_direction(self):
        project = Project(self.manifest)
        first = project.import_video(self.first)
        second = project.import_video(self.second)
        a, b, c = [project.append(source) for source in (first, second, first)]
        project.move(a, 2)
        self.assertEqual([clip.id for clip in project.clips], [b, c, a])
        project.move(a, 0)
        self.assertEqual([clip.id for clip in project.clips], [a, b, c])
        self.assertEqual(project.duration_ms, 8000)

    def test_invalid_edit_leaves_timeline_unchanged(self):
        project = Project(self.manifest)
        clip = project.append(project.import_video(self.first))
        project.trim(clip, 500, 2500)
        before = project.clips
        for start, end in [(-1, 1000), (1, 3001), (20, 20), (50, 20), (True, 700), (1, 999.5)]:
            with self.subTest(start=start, end=end), self.assertRaisesRegex(ValueError, 'mốc'):
                project.trim(clip, start, end)
        for cut in (499, 500, 2500, 2501, 1000.0):
            with self.subTest(cut=cut), self.assertRaisesRegex(ValueError, 'tách'):
                project.split(clip, cut)
        for index in (-1, 1, True, 0.0):
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, 'vị trí'):
                project.move(clip, index)
        with self.assertRaisesRegex(ValueError, 'clip'):
            project.trim('missing', 0, 3000)
        with self.assertRaisesRegex(ValueError, 'video'):
            project.append('missing')
        self.assertEqual(project.clips, before)
        self.assertEqual(project.duration_ms, 2000)

    def test_undo_restores_each_edit_without_recording_noops_or_invalid_actions(self):
        project = Project(self.manifest)
        self.assertFalse(project.undo())
        media = project.import_video(self.first)
        left = project.append(media)
        project.trim(left, 500, 2500)
        right = project.split(left, 1500)
        project.move(right, 0)
        project.move(right, 0)
        project.trim(right, 1500, 2500)
        with self.assertRaises(ValueError):
            project.trim(right, 2000, 2000)
        self.assertTrue(project.undo())
        self.assertEqual([c.id for c in project.clips], [left, right])
        self.assertTrue(project.undo())
        self.assertEqual([(c.id, c.in_ms, c.out_ms) for c in project.clips], [(left, 500, 2500)])
        self.assertTrue(project.undo())
        self.assertEqual(project.duration_ms, 3000)
        self.assertTrue(project.undo())
        self.assertEqual(project.duration_ms, 0)
        self.assertIn(media, project.media)
        self.assertTrue(project.undo())
        self.assertEqual(project.media, {})
        self.assertFalse(project.undo())

    def test_save_and_reopen_preserve_order_edits_and_sources(self):
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (self.first, self.second)]
        project = Project(self.manifest)
        a, b = [project.append(project.import_video(p)) for p in (self.first, self.second)]
        c = project.split(a, 1000)
        project.trim(c, 1200, 2600)
        project.move(b, 0)
        project.save()
        reopened = Project(self.manifest)
        self.assertEqual(reopened.media, project.media)
        self.assertEqual([(clip.id, clip.in_ms, clip.out_ms) for clip in reopened.clips],
                         [(b, 0, 2000), (a, 0, 1000), (c, 1200, 2600)])
        self.assertEqual(reopened.duration_ms, 4400)
        self.assertFalse(reopened.undo())
        reopened.move(a, 0)
        reopened.save()
        reopened.undo()
        reopened.save()
        self.assertEqual(Project(self.manifest).clips, project.clips)
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in (self.first, self.second)], before)

    def test_save_refuses_an_external_manifest_change(self):
        project = Project(self.manifest)
        alternate = Project(self.manifest)
        project.append(project.import_video(self.first))
        project.save()
        snapshot = self.manifest.read_bytes()
        with self.assertRaisesRegex(OSError, 'thay đổi'):
            alternate.save()
        self.assertEqual(self.manifest.read_bytes(), snapshot)
        project.trim(project.clips[0].id, 500, 1500)
        self.manifest.write_bytes(snapshot + b'\n')
        with self.assertRaisesRegex(OSError, 'thay đổi'):
            project.save()
        self.assertEqual(self.manifest.read_bytes(), snapshot + b'\n')
        reopened = Project(self.manifest)
        self.manifest.unlink()
        with self.assertRaisesRegex(OSError, 'thay đổi'):
            reopened.save()
        self.assertFalse(self.manifest.exists())

    def test_failed_atomic_replace_leaves_last_save_and_cleans_up(self):
        project = Project(self.manifest)
        clip = project.append(project.import_video(self.first))
        project.save()
        last_save = self.manifest.read_bytes()
        project.trim(clip, 100, 2700)
        with patch('video_edit_project.os.replace', side_effect=PermissionError('blocked')):
            with self.assertRaisesRegex(OSError, 'Không lưu được timeline'):
                project.save()
        self.assertEqual(self.manifest.read_bytes(), last_save)
        self.assertEqual(list(self.manifest.parent.iterdir()), [self.manifest])
        project.save()
        self.assertEqual(Project(self.manifest).duration_ms, 2600)

    def test_bad_manifest_is_rejected_without_modification(self):
        source = str(self.first.resolve())
        base = {'version': 1, 'media': {'a': {'path': source, 'duration_ms': 3000}},
                'clips': [{'id': 'b', 'media_id': 'a', 'in_ms': 1000, 'out_ms': 2000}]}
        clip = base['clips'][0]
        self.manifest.parent.mkdir(parents=True)
        for invalid in ('{', json.dumps([]), json.dumps({**base, 'version': 999}),
                        json.dumps({**base, 'version': 2, 'clips': [{**clip, 'effect': 'unknown'}]}),
                        json.dumps({**base, 'version': 2, 'clips': [None]}),
                        json.dumps({**base, 'version': True}),
                        json.dumps({**base, 'media': {'a': {'path': source, 'duration_ms': True}}}),
                        json.dumps({**base, 'media': {'a': {'path': 'relative.mp4', 'duration_ms': 3000}}}),
                        json.dumps({**base, 'clips': [{**clip, 'media_id': 'missing'}]}),
                        json.dumps({**base, 'clips': [{**clip, 'out_ms': 3001}]}),
                        json.dumps({**base, 'clips': [{**clip, 'id': 'a'}]}),
                        json.dumps({**base, 'clips': [clip, clip]})):
            with self.subTest(invalid=invalid):
                self.manifest.write_text(invalid, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'timeline'):
                    Project(self.manifest)
                self.assertEqual(self.manifest.read_text(encoding='utf-8'), invalid)

    def test_effect_strength_follows_split_and_is_undoable_after_reopening(self):
        project = Project(self.manifest)
        clip = project.append(project.import_video(self.first))
        self.assertEqual(project.clips[0].effect_strength, 100)
        project.set_effect(clip, 'blur', 37)
        right = project.split(clip, 1000)
        project.save()
        reopened = Project(self.manifest)
        self.assertEqual([(c.effect, c.effect_strength) for c in reopened.clips], [('blur', 37)] * 2)
        for invalid in (-1, 101, True, 12.5, '40'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                reopened.set_effect(right, 'blur', invalid)
        reopened.set_effect(right, 'blur', 0)
        self.assertEqual([c.effect_strength for c in reopened.clips], [37, 0])
        self.assertTrue(reopened.undo())
        self.assertEqual([c.effect_strength for c in reopened.clips], [37, 37])
        self.assertFalse(reopened.undo())

    def test_legacy_effect_preserves_its_original_full_strength(self):
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text(json.dumps({
            'version': 2, 'media': {'a': {'path': str(self.first.resolve()), 'duration_ms': 3000}},
            'clips': [{'id': 'b', 'media_id': 'a', 'in_ms': 0, 'out_ms': 1000, 'effect': 'mono'}],
        }), encoding='utf-8')
        clip = Project(self.manifest).clips[0]
        self.assertEqual((clip.effect, clip.effect_strength), ('mono', 100))

    def test_loading_preserves_a_missing_source_reference(self):
        source = self.manifest.parent.parent.parent / 'Cảnh đã chuyển.mp4'
        shutil.copyfile(self.first, source)
        project = Project(self.manifest)
        media = project.import_video(source)
        project.append(media)
        project.save()
        source.unlink()
        reopened = Project(self.manifest)
        self.assertEqual(reopened.media[media].path, source.resolve())
        self.assertEqual(reopened.duration_ms, 3000)

    def test_public_values_cannot_mutate_project_state(self):
        project = Project(self.manifest)
        media = project.import_video(self.first)
        project.append(media)
        snapshot = project.media
        with self.assertRaises(FrozenInstanceError):
            snapshot[media].duration_ms = 100
        with self.assertRaises(FrozenInstanceError):
            project.clips[0].in_ms = 50
        snapshot.clear()
        self.assertIn(media, project.media)
        self.assertEqual(project.duration_ms, 3000)
