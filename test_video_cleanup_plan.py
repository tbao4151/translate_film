from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib

import engine
from video_cleanup_plan import Item, Plan, PlanStore, Rect, approved_cuts, kept_ranges, remap_cues


def png(rgba: bytes = b'\x10\x20\x30\x40', width: int = 1) -> bytes:
    def chunk(name, data):
        return (struct.pack('>I', len(data)) + name + data
                + struct.pack('>I', zlib.crc32(name + data)))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, 1, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00' + rgba * width)) + chunk(b'IEND', b''))


def item(item_id, start=1000, end=4000, *, kind='logo', rect=Rect(.1, .1, .2, .2), action=None):
    return Item(item_id, kind, start, end, 'Rà soát cảnh', start, rect,
                'approved' if action is not None else 'pending', action)


class TimelineTests(unittest.TestCase):
    def test_half_open_overlapping_cuts_and_cues(self):
        plan = Plan(('video.mp4', 1, 1), 10000, 0, (
            item('a', 1000, 3000, action='cut'), item('b', 2000, 3500, action='cut'),
            item('c', 3500, 4000, action='cut'), item('d', 7000, 8000, action='cut'),
            item('pending', 4000, 5000), item('skipped', 9000, 10000),
        ), None, None)
        plan = replace(plan, items=(*plan.items[:-1], replace(plan.items[-1], status='skipped')))
        cuts = approved_cuts(plan)
        self.assertEqual(cuts, ((1000, 4000), (7000, 8000)))
        kept = kept_ranges(10000, cuts)
        self.assertEqual(kept, ((0, 1000, 0), (4000, 7000, 1000), (8000, 10000, 4000)))
        self.assertEqual(remap_cues([
            engine.Cue(.5, 4.5, 'Một'), engine.Cue(6.5, 8.5, 'Hai'), engine.Cue(1.2, 2, 'Bỏ'),
        ], kept), ([engine.Cue(.5, 1.5, 'Một'), engine.Cue(3.5, 4.5, 'Hai')], [1, 2]))
        self.assertEqual(remap_cues([engine.Cue(4, 7, 'Biên')], kept),
                         ([engine.Cue(1, 4, 'Biên')], []))
        self.assertEqual(kept_ranges(10000, ()), ((0, 10000, 0),))


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / 'Dự án tiếng Việt'
        self.root = self.project / 'revisions' / 'old'
        self.video = Path(temp.name) / 'phim gốc.mp4'
        self.video.write_bytes(b'original video sample')
        self.store = PlanStore(self.root, self.video, 10000, engine.project_lock)

    def new_store(self, video=None):
        return PlanStore(self.project / 'revisions' / 'new', video or self.video, 10000, engine.project_lock)

    def test_store_locks_project_root(self):
        with engine.project_lock(self.project):
            with self.assertRaises(RuntimeError):
                self.store.load()

    def test_snapshot_holds_shared_lock_and_releases_on_exception(self):
        expected = self.store.load()
        other = self.new_store()
        with self.assertRaisesRegex(ValueError, 'publication cancelled'):
            with self.store.snapshot() as (plan, assets):
                self.assertEqual(plan, expected)
                self.assertEqual(assets, {})
                with self.assertRaises(RuntimeError):
                    other.update(0, lambda p: replace(p, items=(item('other'),)))
                raise ValueError('publication cancelled')
        self.assertEqual(other.update(0, lambda p: replace(p, items=(item('other'),))).revision, 1)

    def test_stale_tab_and_scan_merge_preserve_manual_item(self):
        old = self.store.load()
        self.assertEqual(old.source_id, tuple(engine.file_id(self.video)))
        approved = item('manual', action='blur')
        edited = self.store.update(old.revision, lambda p: replace(p, items=(approved,)))
        with self.assertRaises(RuntimeError):
            self.store.update(old.revision, lambda p: self.fail('stale update called the editor'))
        merged = self.store.merge_pending([
            item('overlap', 1000, 3950, rect=Rect(.11, .1, .2, .2)),
            item('another-kind', kind='text'), item('another-area', rect=Rect(.5, .1, .2, .2)),
            item('another-time', 3900, 5000), item('manual', 6000, 7000),
        ])
        self.assertEqual(merged.revision, edited.revision + 1)
        self.assertEqual([i.id for i in merged.items], ['manual', 'another-kind', 'another-area', 'another-time'])
        self.assertEqual(merged.items[0], approved)
        self.assertEqual(self.store.merge_pending([item('another-kind', kind='text')]), merged)
        self.assertEqual(PlanStore(self.root, self.video, 10000, engine.project_lock).load(), merged)

    def test_rescan_adds_moving_text_without_changing_a_legacy_approval(self):
        from video_cleanup_plan import TimedRect

        old = item('old-text', kind='text', action='blur')
        self.store.update(0, lambda plan: replace(plan, items=(old,)))
        moving = replace(old, id='new-text', status='pending', action=None,
                         positions=(TimedRect(old.start_ms + 100, Rect(.1, .1, .4, .2)),))
        added = self.store.merge_pending([moving])
        self.assertEqual(added.items, (old, moving))
        self.assertEqual(self.store.merge_pending([replace(moving, id='repeat-scan')]), added)

    def test_scan_cannot_approve_candidates(self):
        with self.assertRaises(ValueError):
            self.store.merge_pending([item('scan', action='cut')])
        self.assertEqual(self.store.load().items, ())

    def test_invalid_plan_edits_do_not_commit(self):
        unchanged = self.store.load()
        valid = item('a', kind='content')
        for invalid in (
            replace(valid, start_ms=True), replace(valid, end_ms=10001),
            replace(valid, evidence_ms=10000), replace(valid, rect=Rect(float('nan'), .1, .2, .2)),
            replace(valid, rect=Rect(.9, .1, .2, .2)), replace(valid, action='cut'),
            replace(valid, status='approved'), replace(valid, status='approved', action='zoom'),
            replace(valid, status='approved', action='cover', rect=None),
            replace(valid, status='approved', action='overlay'), replace(valid, kind='unknown'),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.store.update(0, lambda p: replace(p, items=(invalid,)))
        with self.assertRaises(ValueError):
            self.store.update(0, lambda p: replace(p, items=(valid, valid)))
        with self.assertRaises(ValueError):
            self.store.update(0, lambda p: replace(p, duration_ms=20000))
        self.assertEqual(self.store.load(), unchanged)

    def test_cannot_approve_cuts_that_remove_entire_source(self):
        with self.assertRaises(ValueError):
            self.store.update(0, lambda p: replace(p, items=(
                item('first', 0, 5000, action='cut'), item('last', 5000, 10000, action='cut'),
            )))
        self.assertEqual(self.store.load().revision, 0)

    def test_corrupt_plan_is_not_an_empty_plan(self):
        self.root.mkdir(parents=True)
        path = self.root / 'video-cleanup.json'
        path.write_text('{', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.store.load()
        with self.assertRaises(ValueError):
            self.store.update(0, lambda p: p)
        self.assertEqual(path.read_text(encoding='utf-8'), '{')

    def test_changed_source_cannot_reuse_saved_plan(self):
        self.store.merge_pending([item('one')])
        self.video.write_bytes(b'new video')
        with self.assertRaises(ValueError):
            self.store.load()
        with self.assertRaises(ValueError):
            PlanStore(self.root, self.video, 10000, engine.project_lock).load()

    def test_import_checks_source_and_never_overwrites_destination(self):
        self.store.merge_pending([item('candidate')])
        approved = item('approved', action='cut')
        prior = self.store.update(1, lambda p: replace(p, items=(*p.items, approved)))
        other = self.video.with_name('other.mp4')
        other.write_bytes(self.video.read_bytes())
        with self.assertRaises(ValueError):
            self.new_store(other).import_approved(self.store, 0, prior.revision)
        dest = self.new_store()
        imported = dest.import_approved(self.store, 0, prior.revision)
        self.assertEqual(imported.items, (approved,))
        self.assertEqual(dest.load(), imported)
        with self.assertRaises((ValueError, RuntimeError)):
            dest.import_approved(self.store, imported.revision, prior.revision)
        self.assertEqual(dest.load(), imported)

    def test_import_rejects_source_changes_after_confirmation(self):
        approved = item('reviewed', action='cut')
        shown = self.store.update(0, lambda p: replace(p, items=(approved,)))
        changed = self.store.update(shown.revision, lambda p: replace(p, items=(
            replace(approved, end_ms=5000),
        )))
        dest = self.new_store()
        before = dest.load()
        with self.assertRaises(RuntimeError):
            dest.import_approved(self.store, before.revision, shown.revision)
        self.assertEqual(dest.load(), before)
        self.assertFalse(dest.root.exists())
        self.assertEqual(dest.import_approved(self.store, before.revision, changed.revision).items,
                         changed.items)

    def test_asset_rejects_invalid_and_escaping_paths(self):
        for asset_id in ('../outside.png', '..\\outside.png', 'f' * 32):
            with self.subTest(asset_id=asset_id), self.assertRaises(ValueError):
                self.store.asset(asset_id)
        for data in (b'not-a-png', b'x' * (4 * 1024 * 1024 + 1), png(width=2049),
                     b'\xff\xd8\xff\xc0\x00\x0b\x08\x08\x01\x00\x01\x01\x01\x11\x00'):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                self.store.save_asset('logo', data, 0)
        self.assertEqual(self.store.load().revision, 0)


@unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg is required to normalize images')
class AssetTests(unittest.TestCase):
    setUp = StoreTests.setUp
    new_store = StoreTests.new_store

    def test_normalized_asset_preserves_alpha_in_unicode_project(self):
        saved = self.store.save_asset('logo', png(), 0)
        asset = self.store.asset(saved.logo)
        self.assertTrue(asset.is_file())
        decoded = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(asset), '-frames:v', '1',
                                  '-pix_fmt', 'rgba', '-f', 'rawvideo', 'pipe:1'],
                                 capture_output=True, check=True, timeout=15)
        self.assertEqual(decoded.stdout, b'\x10\x20\x30\x40')

    def test_snapshot_exposes_both_current_asset_paths(self):
        saved = self.store.save_asset('logo', png(), 0)
        saved = self.store.save_asset('map_sample', png(), saved.revision)
        paths = {asset_id: self.store.asset(asset_id) for asset_id in (saved.logo, saved.map_sample)}
        with self.store.snapshot() as (plan, assets):
            self.assertEqual(plan, saved)
            self.assertEqual(set(assets), set(paths))
            for asset_id, asset in assets.items():
                self.assertTrue(asset.samefile(paths[asset_id]))

    def test_jpeg_is_decoded_and_normalized_as_png(self):
        jpeg = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=16x16',
                               '-frames:v', '1', '-c:v', 'mjpeg', '-f', 'image2pipe', 'pipe:1'],
                              capture_output=True, check=True, timeout=15).stdout
        saved = self.store.save_asset('map_sample', jpeg, 0)
        normalized = self.store.asset(saved.map_sample).read_bytes()
        self.assertEqual(normalized[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack_from('>II', normalized, 16), (16, 16))

    def test_asset_path_cannot_be_redirected_outside_storage(self):
        saved = self.store.save_asset('logo', png(), 0)
        asset = self.store.asset(saved.logo)
        outside = self.project.parent / 'external assets'
        directory = asset.parent
        directory.rename(outside)
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(directory))
        else:
            directory.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.store.asset(saved.logo)

    def test_logo_replacement_requires_review_of_logo_and_overlay_only(self):
        saved = self.store.save_asset('logo', png(), 0)
        logo, overlay, blur = (item('logo', action='logo'), item('overlay', kind='content', action='overlay'),
                               item('blur', kind='content', action='blur'))
        edited = self.store.update(saved.revision, lambda p: replace(p, items=(logo, overlay, blur)))
        with self.assertRaises(ValueError):
            self.store.update(edited.revision, lambda p: replace(p, items=(replace(overlay, rect=None),)))
        sample = self.store.save_asset('map_sample', png(), edited.revision)
        self.assertNotEqual(sample.logo, sample.map_sample)
        self.assertEqual(sample.items, edited.items)
        revised = self.store.save_asset('logo', png(b'\xff\x00\x00\xff'), sample.revision)
        self.assertEqual(revised.items, (replace(logo, status='pending', action=None),
                                         replace(overlay, status='pending', action=None), blur))
        self.assertEqual(revised.map_sample, sample.map_sample)
        with self.assertRaises(ValueError):
            self.store.asset(saved.logo)

    def test_import_copies_both_assets_into_new_revision(self):
        saved = self.store.save_asset('logo', png(), 0)
        saved = self.store.save_asset('map_sample', png(), saved.revision)
        approved = item('approved', kind='content', action='overlay')
        previous = self.store.update(saved.revision, lambda p: replace(p, items=(approved, item('pending'))))
        dest = self.new_store()
        imported = dest.import_approved(self.store, 0, previous.revision)
        self.assertEqual(imported.items, (approved,))
        for original, copied in ((previous.logo, imported.logo), (previous.map_sample, imported.map_sample)):
            original_path, copied_path = self.store.asset(original), dest.asset(copied)
            expected_directory = self.project / 'revisions' / 'new' / 'video-cleanup-assets'
            self.assertTrue(copied_path.parent.samefile(expected_directory))
            self.assertFalse(original_path.samefile(copied_path))
            self.assertEqual(copied_path.read_bytes(), original_path.read_bytes())

    def test_import_copies_only_images_used_by_approved_items(self):
        added = self.store.save_asset('image', png(), 0, label='Ảnh dùng lại.png')
        both = self.store.save_asset('image', png(), added.revision)
        used = added.images[0]
        overlay = replace(item('chosen', kind='content', action='overlay'), image_id=used.id)
        prior = self.store.update(both.revision, lambda p: replace(p, items=(overlay,)))
        expected = self.store.asset(used.id).read_bytes()
        self.store.asset(both.images[1].id).unlink()  # Unused input must not block the import.
        dest = self.new_store()
        imported = dest.import_approved(self.store, 0, prior.revision)
        self.assertEqual(len(imported.images), 1)
        new = imported.images[0]
        self.assertNotEqual(new.id, used.id)
        self.assertEqual(new.label, used.label)
        self.assertEqual(imported.items, (replace(overlay, image_id=new.id),))
        self.assertEqual(dest.asset(new.id).read_bytes(), expected)
        for stale_id in (used.id, both.images[1].id):
            with self.assertRaises(ValueError):
                dest.asset(stale_id)

    def test_v1_logo_plan_loads_without_image_library(self):
        saved = self.store.save_asset('logo', png(), 0)
        overlay = item('legacy', kind='content', action='overlay')
        prior = self.store.update(saved.revision, lambda p: replace(p, items=(overlay,)))
        path = self.root / 'video-cleanup.json'
        old = engine.load_json(path)
        old['version'] = 1
        old.pop('images')
        old['items'][0].pop('image_id')
        engine.save_json(path, old)
        self.assertEqual(self.store.load(), prior)

    def test_import_rejects_corrupted_png_without_changing_destination(self):
        saved = self.store.save_asset('logo', png(), 0)
        saved = self.store.save_asset('map_sample', png(), saved.revision)
        prior = self.store.update(saved.revision, lambda p: replace(p, items=(item('approved', action='logo'),)))
        source = self.store.asset(saved.map_sample)
        original = source.read_bytes()
        idat = original.index(b'IDAT')
        corrupt_body = bytearray(original)
        corrupt_body[idat + 4] ^= 1
        bad_stream = b'IDAT' + b'invalid compressed data'
        idat_end = idat + 8 + struct.unpack_from('>I', original, idat - 4)[0]
        invalid_data = (original[:idat - 4] + struct.pack('>I', len(bad_stream) - 4)
                        + bad_stream + struct.pack('>I', zlib.crc32(bad_stream)) + original[idat_end:])
        corruptions = {'header_only': original[:33], 'missing_end': original[:-12],
                       'damaged_pixels': bytes(corrupt_body), 'invalid_compression': invalid_data}
        for label, corrupt in corruptions.items():
            with self.subTest(corruption=label):
                root = self.project / 'revisions' / label
                dest = PlanStore(root, self.video, 10000, engine.project_lock)
                before = dest.load()
                source.write_bytes(corrupt)
                with self.assertRaises(ValueError):
                    dest.import_approved(self.store, before.revision, prior.revision)
                self.assertEqual(dest.load(), before)
                self.assertFalse(root.exists())


if __name__ == '__main__':
    unittest.main()
