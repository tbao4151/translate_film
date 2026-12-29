"""Real browser playback and SRT persistence with synthetic video; requires Playwright and Chrome."""
import hashlib
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import engine
from manual_subtitles import ManualSession
from video_review import VideoReview


def wait_for(page, expression, timeout=15):
    """Poll via DevTools evaluation rather than in-page eval, which CSP rejects."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if page.evaluate(expression):
            return
        time.sleep(.05)
    raise AssertionError(f'Browser condition timed out: {expression}')


class BrowserReview(unittest.TestCase):
    @staticmethod
    def read_plan(review, store):
        # Serialize with the browser's background cleanup-state GETs.
        with review.cleanup.io_lock:
            return store.load()

    def cleanup_fixture(self, root, portrait=False):
        from video_cleanup_plan import Item, PlanStore
        video = root / 'mau.mp4'
        size = '360x640' if portrait else '640x360'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=size={size}:rate=12',
                        '-t', '8', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(video)], check=True)
        cues = [engine.Cue(.2, 2, 'Bản dịch')]
        auto = root / 'auto.vi.srt'
        engine.write_srt(auto, cues)
        session = ManualSession(None, auto, [], cues, read_srt=engine.read_srt,
                                write_srt=engine.write_srt, write_backup=engine.atomic_text)
        store = PlanStore(root, video, 8000, engine.project_lock)
        if not portrait:
            store.merge_pending([Item(name, 'ad', start, end, 'Dấu hiệu minh họa', start, None)
                                 for name, start, end in [('a', 1000, 3000), ('b', 2000, 4000), ('c', 5000, 6000)]])
        from video_cleanup_session import CleanupSession
        review = VideoReview(video, session, lambda: engine.project_lock(root), duration=8,
                             cleanup=CleanupSession(store, video))
        self.addCleanup(review.close)
        return review, store

    def test_saved_vietnamese_cue_plays_inside_editor(self):
        from playwright.sync_api import sync_playwright
        from unittest.mock import patch
        import wave

        with tempfile.TemporaryDirectory() as temp:
            review, _ = self.cleanup_fixture(Path(temp))

            def synthesize(config, texts, dest, job):
                self.assertEqual(texts, ['Bản dịch'])
                dest.mkdir()
                wav_path = dest / '000001.wav'
                with wave.open(str(wav_path), 'wb') as wav:
                    wav.setparams((1, 2, 24000, 0, 'NONE', ''))
                    wav.writeframes((b'\x00\x08' * 48 + b'\x00\xf8' * 48) * 250)
                return [wav_path]

            with patch('video_dubbing.synthesize', synthesize), sync_playwright() as p:
                browser = p.chromium.launch(channel='chrome', headless=True)
                page = browser.new_page()
                page.goto(review.url)
                wait_for(page, "() => document.querySelector('video').readyState >= 2")
                page.locator('#dubPreview').click()
                page.locator('#dubAudio').wait_for()
                if page.locator('#dubAudio').evaluate('(a) => a.paused'):
                    page.locator('#dubAudio').evaluate('(a) => a.play()')
                wait_for(page, "() => document.querySelector('#dubAudio').currentTime > .05")
                self.assertTrue(page.locator('#video').evaluate('(v) => v.paused'))
                page.locator('#dubStop').click()
                page.locator('#dubAudio').wait_for(state='hidden')
                page.locator('#finish').click()
                wait_for(page, "() => document.querySelector('main').textContent.includes('Đã kết thúc phiên')")
                browser.close()
            review.close()

    def test_cleanup_workspace_tracks_and_responsive_inspector(self):
        from playwright.sync_api import sync_playwright
        from video_cleanup_plan import Item, Rect

        tmp = tempfile.TemporaryDirectory(prefix='editor_workspace_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        from dataclasses import replace
        box = Rect(.1, .2, .3, .2)
        store.update(0, lambda plan: replace(plan, items=(
            Item('mask', 'text', 1000, 5000, 'Vùng chữ mẫu', 1000, box, 'approved', 'blur'),
            Item('mask2', 'content', 2000, 3000, 'Vùng mẫu chồng mốc', 2000, box, 'approved', 'cover'),
            Item('cut', 'ad', 6000, 7000, 'Đoạn mẫu', 6500, None, 'approved', 'cut'),
            Item('pending', 'logo', 1000, 6000, 'Đề xuất mẫu', 1100, box),
        )))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            page.locator('[data-track=proposal] .cleanupClip').wait_for()
            stage = page.locator('#previewPanel').bounding_box()
            inspector = page.locator('#inspectorPanel').bounding_box()
            timeline = page.locator('#cleanupTimelineFields').bounding_box()
            self.assertGreaterEqual(inspector['x'], stage['x'] + stage['width'])
            self.assertGreaterEqual(timeline['y'], stage['y'] + stage['height'])
            self.assertGreaterEqual(timeline['width'], stage['width'] + inspector['width'])
            self.assertLess(timeline['y'] + timeline['height'], 800)
            self.assertEqual(page.locator('#cleanupTimelineBody .cleanupTrackLabel').all_text_contents(),
                             ['Thước thời gian', 'Video nguồn', 'Phụ đề Việt', 'Vùng che / mờ',
                              'Logo / ảnh', 'Cắt bỏ', 'Đề xuất', 'Chỉnh khoảng'])
            self.assertEqual(page.locator('[data-track=mask] .cleanupLane').count(), 2)
            self.assertEqual(page.locator('#cleanupTicks .ruler-tick').all_text_contents(),
                             ['00:00:00,000', '00:00:02,000', '00:00:04,000', '00:00:06,000', '00:00:08,000'])
            wait_for(page, "() => document.querySelector('video').readyState >= 2")
            page.locator('#cleanupRuler').click(position={'x': 50, 'y': 20})
            wait_for(page, """() => {
                const ruler = document.querySelector('#cleanupRuler').getBoundingClientRect();
                const line = document.querySelector('#cleanupPlayheadLine').getBoundingClientRect();
                return !document.querySelector('video').seeking && Math.abs(line.x - ruler.x - 50) <= 2;
            }""")
            self.assertGreater(page.locator('#cleanupPlayheadLine').bounding_box()['height'], 150)
            page.get_by_role('tab', name='Hiệu ứng').press('ArrowRight')
            self.assertEqual(page.get_by_role('tab', name='Tài nguyên').get_attribute('aria-selected'), 'true')
            page.locator('.cleanupSubtitleClip').click()
            self.assertEqual(page.get_by_role('tab', name='Phụ đề').get_attribute('aria-selected'), 'true')
            page.locator('#edit').fill('Phụ đề đã sửa trong workspace')
            page.locator('#save').click()
            wait_for(page, "() => document.querySelector('.cleanupSubtitleClip').textContent.includes('đã sửa')")
            page.locator('[data-track=mask] .cleanupClip').first.click()
            self.assertEqual(page.get_by_role('tab', name='Hiệu ứng').get_attribute('aria-selected'), 'true')
            self.assertEqual(page.locator('#cleanupTrimEnd').get_attribute('title'), 'Mốc cuối: 00:00:05,000')
            page.set_viewport_size({'width': 390, 'height': 860})
            stage = page.locator('#previewPanel').bounding_box()
            timeline = page.locator('#cleanupTimelineFields').bounding_box()
            inspector = page.locator('#inspectorPanel').bounding_box()
            self.assertGreaterEqual(timeline['y'], stage['y'] + stage['height'])
            self.assertGreaterEqual(inspector['y'], timeline['y'] + timeline['height'])
            self.assertEqual(page.evaluate('document.documentElement.scrollWidth'), 390)
            page.locator('#cleanupToggle').click()
            self.assertTrue(page.locator('#cleanupTimelineFields').is_hidden())
            self.assertTrue(page.locator('#edit').is_visible())
            self.assertEqual(errors, [])
            browser.close()

    def test_cleanup_timeline_tools_cut_a_new_range_without_a_proposal(self):
        from playwright.sync_api import expect, sync_playwright

        tmp = tempfile.TemporaryDirectory(prefix='editor_direct_cut_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        with sync_playwright() as p, p.chromium.launch(channel='chrome', headless=True) as browser:
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            tools = page.get_by_role('group', name='Công cụ timeline')
            expect(tools).to_be_visible(timeout=3000)
            cut = tools.get_by_role('button', name='Cắt khoảng này')
            expect(cut).to_be_disabled()
            tools.get_by_role('button', name='Tạo khoảng mới').click()
            page.locator('#cleanupStart').fill('1.5')
            page.locator('#cleanupEnd').fill('2.5')
            page.once('dialog', lambda dialog: dialog.dismiss())
            cut.click()
            self.assertEqual(self.read_plan(review, store).items, ())
            page.once('dialog', lambda dialog: dialog.accept())
            cut.click()
            expect(page.locator('[data-track=cut] .cleanupClip')).to_have_count(1)
            item, = self.read_plan(review, store).items
            self.assertEqual((item.start_ms, item.end_ms, item.action, item.status), (1500, 2500, 'cut', 'approved'))
            page.reload()
            page.locator('#cleanupToggle').click()
            expect(page.locator('[data-track=cut] .cleanupClip')).to_have_count(1)

    def test_cleanup_new_draft_prompts_before_replacement_or_finish(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix='editor_draft_') as tmp, sync_playwright() as p:
            review, _ = self.cleanup_fixture(Path(tmp))
            try:
                with p.chromium.launch(channel='chrome', headless=True) as browser:
                    page = browser.new_page()
                    page.goto(review.url)
                    page.locator('#cleanupToggle').click()
                    page.locator('#cleanupNew').click()
                    page.locator('#cleanupEnd').fill('4.5')
                    page.locator('#cleanupDraw').click()
                    stage = page.locator('#stage').bounding_box()
                    page.mouse.move(stage['x'] + stage['width'] * .2, stage['y'] + stage['height'] * .3)
                    page.mouse.down()
                    page.mouse.move(stage['x'] + stage['width'] * .4, stage['y'] + stage['height'] * .5)
                    page.mouse.up()
                    self.assertTrue(page.locator('#cleanupLayer .region').is_visible())
                    page.locator('#cleanupToggle').click()
                    page.locator('#cleanupToggle').click()
                    self.assertTrue(page.locator('#cleanupLayer .region').is_visible())
                    page.locator('#subtitlesTab').click()
                    page.locator('#effectsTab').click()
                    self.assertEqual(page.locator('#cleanupEnd').input_value(), '4.5')
                    for control in (page.locator('.cleanupClip').first, page.locator('#cleanupNew'), page.locator('#finish')):
                        messages = []
                        def dismiss(dialog):
                            messages.append(dialog.message)
                            dialog.dismiss()
                        page.once('dialog', dismiss)
                        control.click()
                        page.remove_listener('dialog', dismiss)
                        self.assertTrue(messages, 'Replacing or closing an unsaved new range needs confirmation')
                        self.assertEqual(page.locator('#cleanupEnd').input_value(), '4.5')
                    page.once('dialog', lambda dialog: dialog.accept())
                    page.locator('.cleanupClip').first.click()
                    self.assertNotEqual(page.locator('#cleanupEnd').input_value(), '4.5')
            finally:
                review.close()

    def test_cleanup_paging_upload_keeps_draft_and_guards_logo_replacement(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright
        from test_video_cleanup_plan import png
        from video_cleanup_plan import Item, Rect

        with tempfile.TemporaryDirectory(prefix='editor_asset_page_') as tmp, sync_playwright() as p:
            review, store = self.cleanup_fixture(Path(tmp), portrait=True)
            try:
                plan = store.save_asset('logo', png(), 0)
                store.update(plan.revision, lambda plan: replace(plan, items=tuple(
                    Item(f'item-{i}', 'logo', 500, 5000, 'Mục mẫu', 500, Rect(.1,.2,.3,.2), 'approved','overlay')
                    for i in range(51))))
                with p.chromium.launch(channel='chrome', headless=True) as browser:
                    page = browser.new_page()
                    page.goto(review.url)
                    page.locator('#cleanupToggle').click()
                    page.locator('#cleanupNext').click()
                    wait_for(page, "() => document.querySelector('#cleanupPage').textContent.includes('Trang 2')")
                    page.locator('.cleanupClip').click()
                    page.locator('#cleanupEnd').fill('4.65')
                    page.locator('#assetsTab').click()
                    upload = {'name':'new.png', 'mimeType':'image/png', 'buffer':png()}
                    with page.expect_response(lambda response: response.url.endswith('cleanup/upload/map_sample?page=1')) as response:
                        page.locator('#cleanupMap').set_input_files(upload)
                    self.assertEqual(response.value.json()['page'], 1)
                    wait_for(page, "() => document.querySelector('#cleanupAssetsStatus').textContent.includes('Mẫu bản đồ: đã tải')")
                    self.assertIn('Trang 2', page.locator('#cleanupPage').text_content())
                    self.assertEqual(page.locator('#cleanupEnd').input_value(), '4.65')
                    messages = []
                    def dismiss(dialog):
                        messages.append(dialog.message)
                        dialog.dismiss()
                    page.once('dialog', dismiss)
                    page.locator('#cleanupLogo').set_input_files(upload)
                    self.assertTrue(messages)
                    self.assertIn('chưa lưu', messages[0])
                    self.assertEqual(page.locator('#cleanupEnd').input_value(), '4.65')
                    self.assertEqual(self.read_plan(review, store).items[-1].action, 'overlay')
                    page.once('dialog', lambda dialog: dialog.accept())
                    page.locator('#cleanupLogo').set_input_files(upload)
                    wait_for(page, "() => document.querySelector('#cleanupItemStatus').textContent.includes('Chờ duyệt')")
                    self.assertIn('Trang 2', page.locator('#cleanupPage').text_content())
                    self.assertEqual(page.locator('#cleanupEnd').input_value(), '00:00:05,000')
            finally:
                review.close()

    def test_cleanup_local_images_stay_independent_through_save_and_reload(self):
        from playwright.sync_api import expect, sync_playwright
        from test_video_cleanup_plan import png

        tmp = tempfile.TemporaryDirectory(prefix='editor_images_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        jpeg = subprocess.check_output(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
            'color=c=blue:s=16x16', '-frames:v', '1', '-threads', '1', '-c:v', 'mjpeg',
            '-f', 'image2pipe', 'pipe:1'])
        uploads = [
            {'name':'Ảnh đỏ.png', 'mimeType':'image/png', 'buffer':png(b'\xff\x00\x00\xff')},
            {'name':'Ảnh xanh.jpg', 'mimeType':'image/jpeg', 'buffer':jpeg},
        ]
        with sync_playwright() as p, p.chromium.launch(channel='chrome', headless=True) as browser:
            page = browser.new_page(viewport={'width':1280, 'height':900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            assets = page.get_by_role('tab', name='Tài nguyên')
            picker = page.get_by_label('Ảnh chèn trên timeline')
            upload = page.get_by_label('Tải ảnh chèn riêng (PNG/JPEG)')
            insert = page.get_by_role('button', name='Chèn ảnh đã chọn', exact=True)
            clips = page.locator('[data-track=asset] .cleanupClip')
            assets.click()
            expect(upload).to_be_visible(timeout=4000)
            for file in uploads:
                upload.set_input_files(file)
                expect(picker.locator('option').filter(has_text=file['name'])).to_have_count(1)

            for index, file in enumerate(uploads):
                assets.click()
                picker.select_option(label=file['name'])
                page.get_by_role('button', name='Tạo khoảng mới').click()
                page.locator('#cleanupStart').fill(str(index + 1))
                page.locator('#cleanupEnd').fill(str(index + 4))
                expect(insert).to_be_disabled()
                page.get_by_role('button', name='Vẽ vùng', exact=True).click()
                stage = page.locator('#stage').bounding_box()
                x = .15 + index * .35
                page.mouse.move(stage['x'] + stage['width'] * x, stage['y'] + stage['height'] * .25)
                page.mouse.down()
                page.mouse.move(stage['x'] + stage['width'] * (x + .2), stage['y'] + stage['height'] * .55, steps=4)
                page.mouse.up()
                insert.click()
                expect(clips).to_have_count(index + 1)

            expect(page.locator('[data-track=asset] .cleanupLane')).to_have_count(2)
            page.locator('#cleanupEnd').fill('5.5')
            page.once('dialog', lambda dialog: dialog.accept())
            page.get_by_role('button', name='Lưu hiệu ứng đã duyệt').click()
            expect(page.locator('#cleanupMessage')).to_contain_text('Đã lưu hiệu ứng')
            first, second = self.read_plan(review, store).items
            self.assertEqual([(i.start_ms, i.end_ms, i.status, i.action) for i in (first, second)],
                             [(1000, 4000, 'approved', 'overlay'), (2000, 5500, 'approved', 'overlay')])
            self.assertAlmostEqual(first.rect.x, .15, delta=.01)
            self.assertAlmostEqual(second.rect.x, .5, delta=.01)
            self.assertIsNotNone(first.image_id)
            self.assertIsNotNone(second.image_id)
            self.assertNotEqual(first.image_id, second.image_id)
            self.assertIsNone(self.read_plan(review, store).logo)

            page.reload()
            page.locator('#cleanupToggle').click()
            assets.click()
            for file in uploads:
                expect(picker.locator('option').filter(has_text=file['name'])).to_have_count(1)
            overlay = page.locator('#cleanupLayer .effect img')
            for item, file, channel in zip((first, second), uploads, (0, 2)):
                clips.filter(has_text=file['name']).click()
                page.locator('video').evaluate('v => { v.currentTime = 3; }')
                wait_for(page, "() => !document.querySelector('video').seeking && document.querySelector('video').currentTime === 3")
                expect(overlay).to_be_visible()
                expect(overlay).to_have_attribute('src', f'cleanup/asset/{item.image_id}')
                pixel = overlay.evaluate('''async img => {
                    await img.decode();
                    const canvas = document.createElement('canvas');
                    const context = canvas.getContext('2d');
                    context.drawImage(img, 0, 0, 1, 1);
                    return Array.from(context.getImageData(0, 0, 1, 1).data);
                }''')
                self.assertGreater(pixel[channel], 220)
                self.assertLess(pixel[2 - channel], 30)
            page.locator('video').evaluate('v => { v.currentTime = 6; }')
            expect(overlay).to_be_hidden()
            page.locator('video').evaluate('v => { v.currentTime = 3; }')
            expect(overlay).to_be_visible()
            page.locator('#cleanupEnd').fill('5.7')
            page.locator('#cleanupItems input[type=checkbox]').nth(1).check()
            page.once('dialog', lambda dialog: dialog.accept())
            page.get_by_role('button', name='Đưa về chờ duyệt').click()
            expect(page.locator('#cleanupMessage')).to_contain_text('Đã đưa mục về chờ duyệt')
            expect(overlay).to_be_hidden()
            expect(page.locator('#cleanupEnd')).to_have_value('00:00:05,500')
            self.assertIsNone(self.read_plan(review, store).items[1].image_id)
            self.assertEqual(errors, [])

    def test_cleanup_moves_displayed_ocr_rectangle(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright
        from video_cleanup_plan import Item, Rect, TimedRect

        with tempfile.TemporaryDirectory(prefix='editor_ocr_move_') as tmp, sync_playwright() as p:
            review, store = self.cleanup_fixture(Path(tmp), portrait=True)
            try:
                initial, later = Rect(.1,.2,.2,.1), Rect(.4,.5,.3,.2)
                store.update(0, lambda plan: replace(plan, items=(Item('text', 'text', 500, 5000,
                    'Vùng mẫu', 500, initial, 'approved','blur', positions=(TimedRect(1500, later),)),)))
                with p.chromium.launch(channel='chrome', headless=True) as browser:
                    page = browser.new_page()
                    page.goto(review.url)
                    page.locator('#cleanupToggle').click()
                    page.locator('.cleanupClip').click()
                    page.locator('video').evaluate('v => { v.currentTime = 2; }')
                    wait_for(page, "() => !document.querySelector('video').seeking && document.querySelector('video').currentTime === 2")
                    page.locator('#cleanupMoveRegion').click()
                    region = page.locator('#cleanupLayer .region').bounding_box()
                    stage = page.locator('#stage').bounding_box()
                    self.assertAlmostEqual(region['width'] / stage['width'], .3, delta=.015)
                    x, y = region['x'] + region['width']/2, region['y'] + region['height']/2
                    page.mouse.move(x, y)
                    page.mouse.down()
                    page.mouse.move(x + stage['width'] * .1, y, steps=4)
                    page.mouse.up()
                    page.once('dialog', lambda dialog: dialog.accept())
                    page.locator('#cleanupEdit').click()
                    wait_for(page, "() => document.querySelector('#cleanupMessage').textContent.includes('Đã lưu')")
                    item, = self.read_plan(review, store).items
                    self.assertAlmostEqual(item.rect.x, .5, delta=.02)
                    self.assertEqual((item.rect.y, item.rect.w, item.rect.h), (.5, .3, .2))
                    self.assertEqual(item.positions, ())
            finally:
                review.close()

    def test_cleanup_adjacent_tiny_clips_are_both_pointer_selectable(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright
        from video_cleanup_plan import Item

        with tempfile.TemporaryDirectory(prefix='editor_tiny_clips_') as tmp, sync_playwright() as p:
            review, store = self.cleanup_fixture(Path(tmp), portrait=True)
            try:
                store.update(0, lambda plan: replace(plan, items=tuple(
                    Item(f'item-{i}', 'ad', start, end, 'Đoạn mẫu', start, None)
                    for i, (start, end) in enumerate(((7992, 7996), (7996, 8000))))))
                with p.chromium.launch(channel='chrome', headless=True) as browser:
                    page = browser.new_page()
                    page.goto(review.url)
                    page.locator('#cleanupToggle').click()
                    for i, start in enumerate(('00:00:07,992','00:00:07,996')):
                        clip = page.locator(f'[data-item="item-{i}"]')
                        clip.click(timeout=2500)
                        self.assertEqual(page.locator('#cleanupStart').input_value(), start)
            finally:
                review.close()

    def test_cleanup_shortcuts_do_not_save_hidden_subtitle(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix='editor_shortcuts_') as tmp, sync_playwright() as p:
            review, _ = self.cleanup_fixture(Path(tmp))
            try:
                with p.chromium.launch(channel='chrome', headless=True) as browser:
                    page = browser.new_page()
                    page.goto(review.url)
                    page.locator('#cleanupToggle').click()
                    page.locator('#subtitlesTab').click()
                    page.locator('#edit').fill('Bản nháp chưa lưu')
                    page.locator('#effectsTab').click()
                    page.evaluate("""() => {
                        const original = window.fetch;
                        window.subtitleWrites = 0;
                        window.fetch = (path, ...args) => {
                            if (path === 'save' || path === 'timeline') window.subtitleWrites++;
                            return original(path, ...args);
                        };
                    }""")
                    page.locator('#effectsTab').press('Control+Enter')
                    page.locator('#cleanupRuler').press('Control+s')
                    self.assertEqual(page.evaluate('window.subtitleWrites'), 0)
                    self.assertFalse(review.session.dest.exists())
                    page.locator('#subtitlesTab').click()
                    page.locator('#edit').press('Control+s')
                    wait_for(page, "() => document.querySelector('#saved').textContent.includes('1 lượt')")
                    self.assertEqual(engine.read_srt(review.session.dest)[0].text, 'Bản nháp chưa lưu')
            finally:
                review.close()

    def test_cleanup_letterbox_region(self):
        from playwright.sync_api import sync_playwright
        tmp = tempfile.TemporaryDirectory(prefix='cleanup_review_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1280, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(review.url)
            self.assertTrue(page.get_by_text('Làm sạch video', exact=True).first.is_visible())
            page.get_by_text('Làm sạch video', exact=True).first.click()
            wait_for(page, "() => document.querySelector('video').readyState >= 2")
            page.locator('#stage').evaluate("e => Object.assign(e.style, {width:'500px',height:'400px'})")
            page.locator('#cleanupStart').fill('0.2')
            page.locator('#cleanupEnd').fill('2')
            page.get_by_role('button', name='Vẽ vùng').click()
            stage = page.locator('#stage').bounding_box()
            # The displayed video is centered, 225 x 400, inside the 500 x 400 area.
            x, y = stage['x'] + 137.5, stage['y']
            page.mouse.move(x + 22.5, y + 80)
            page.mouse.down()
            page.mouse.move(x + 135, y + 240, steps=8)
            page.mouse.up()
            page.get_by_role('button', name='Thêm mục thủ công').click()
            wait_for(page, "() => document.querySelectorAll('#cleanupItems li').length === 1")
            item, = self.read_plan(review, store).items
            from dataclasses import asdict
            self.assertEqual(asdict(item.rect), {'x': .1, 'y': .2, 'w': .5, 'h': .4})
            self.assertIsNone(item.action)
            row = page.locator('#cleanupItems li').first
            row.get_by_role('button', name='Xem mục').click()
            wait_for(page, "() => document.querySelector('#cleanupEvidence').naturalWidth > 0")
            row.locator('input[type=checkbox]').check()
            for effect in ('Thay bằng logo của tôi', 'Chèn ảnh của tôi'):
                self.assertTrue(page.get_by_role('button', name=effect).is_disabled())
            from test_video_cleanup_plan import png
            page.get_by_role('tab', name='Tài nguyên').click()
            page.locator('#cleanupLogo').set_input_files({'name':'own.png', 'mimeType':'image/png', 'buffer':png()})
            wait_for(page, "() => document.querySelector('#cleanupAssetPreview').naturalWidth > 0")
            page.get_by_role('tab', name='Hiệu ứng').click()
            wait_for(page, "() => !document.querySelector('#cleanupReplace').disabled")
            display = page.locator('#cleanupLayer .effect')
            page.locator('#cleanupPreview').select_option('overlay')
            self.assertTrue(display.is_visible())
            self.assertNotIn('blur', display.get_attribute('class'))
            self.assertTrue(display.locator('img').is_visible())
            page.locator('#cleanupPreview').select_option('logo')
            self.assertIn('blur', display.get_attribute('class'))
            page.locator('#cleanupPreview').select_option('blur')
            self.assertTrue(display.locator('img').is_hidden(), 'Plain blur must not show the project logo')
            page.locator('#cleanupEnd').fill('1.75')
            self.assertTrue(page.get_by_role('button', name='Thay bằng logo của tôi').is_disabled())
            page.get_by_role('button', name='Lưu chỉnh sửa mục').click()
            wait_for(page, "() => !document.querySelector('#cleanupReplace').disabled")
            self.assertEqual(self.read_plan(review, store).items[0].status, 'pending')
            self.assertEqual(self.read_plan(review, store).items[0].end_ms, 1750)
            page.once('dialog', lambda dialog: dialog.accept())
            page.get_by_role('button', name='Thay bằng logo của tôi').click()
            wait_for(page, "() => document.querySelector('#cleanupSummary').textContent.includes('1 đã duyệt')")
            self.assertEqual(self.read_plan(review, store).items[0].action, 'logo')
            page.locator('#cleanupPreview').select_option('')
            self.assertTrue(display.is_hidden(), 'Khung gốc must hide the approved effect')
            self.assertEqual(errors, [])
            browser.close()

    def test_editor_trims_and_moves_approved_logo_then_uses_whole_video(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright
        from test_video_cleanup_plan import png
        from video_cleanup_plan import Item, Rect

        tmp = tempfile.TemporaryDirectory(prefix='editor_timeline_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        plan = store.save_asset('logo', png(), 0)
        store.update(plan.revision, lambda plan: replace(plan, items=(
            Item('logo', 'logo', 1000, 5000, 'Logo minh họa', 1500, Rect(.1, .2, .3, .2), 'approved', 'overlay'),)))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width':1280, 'height':1000})
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            wait_for(page, "() => document.querySelectorAll('.cleanupClip').length === 1", timeout=5)
            page.locator('.cleanupClip').click()
            wait_for(page, "() => !document.querySelector('#cleanupTrimEnd').disabled && !document.querySelector('video').seeking")
            page.locator('#cleanupTrimEnd').scroll_into_view_if_needed()
            handle = page.locator('#cleanupTrimEnd').bounding_box()
            lane = page.locator('#cleanupTrimLane').bounding_box()
            x, y = handle['x'] + handle['width']/2, handle['y'] + handle['height']/2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x - lane['width']/4, y, steps=6)
            page.mouse.up()
            end = page.locator('#cleanupEnd').input_value()
            # One pointer pixel is roughly 14 ms at this viewport and zoom.
            end_ms = int(page.evaluate('(value) => parseMs(value)', end))
            self.assertAlmostEqual(end_ms, 3000, delta=20)
            page.locator('#stage').evaluate("e => Object.assign(e.style, {width:'500px',height:'400px'})")
            page.locator('#cleanupMoveRegion').click()
            stage = page.locator('#stage').bounding_box()
            x, y = stage['x'] + 137.5 + 56.25, stage['y'] + 120
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 67.5, y + 40, steps=8)
            page.mouse.up()
            self.assertEqual(self.read_plan(review, store).items[0].end_ms, 5000, 'Drag is a draft, not automatic approval')
            page.once('dialog', lambda dialog: dialog.accept())
            page.locator('#cleanupEdit').click()
            wait_for(page, "() => document.querySelector('#cleanupMessage').textContent.includes('Đã lưu')")
            saved, = self.read_plan(review, store).items
            self.assertEqual((saved.start_ms, saved.end_ms, saved.status, saved.action), (1000, end_ms, 'approved', 'overlay'))
            self.assertAlmostEqual(saved.rect.x, .4, delta=.006)
            self.assertAlmostEqual(saved.rect.y, .3, delta=.006)
            page.reload()
            page.locator('#cleanupToggle').click()
            page.locator('.cleanupClip').click()
            self.assertEqual(page.locator('#cleanupEnd').input_value(), end)
            page.locator('#cleanupWhole').click()
            page.once('dialog', lambda dialog: dialog.accept())
            page.locator('#cleanupEdit').click()
            wait_for(page, "() => document.querySelector('#cleanupMessage').textContent.includes('Đã lưu')")
            self.assertEqual((self.read_plan(review, store).items[0].start_ms, self.read_plan(review, store).items[0].end_ms), (0, 8000))
            browser.close()

    def test_cleanup_preview_follows_scanned_text_width_and_position(self):
        from playwright.sync_api import sync_playwright
        from video_cleanup_plan import Item, Rect, TimedRect

        tmp = tempfile.TemporaryDirectory(prefix='cleanup_review_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        store.merge_pending([Item('text', 'text', 500, 3000, 'Dòng mẫu', 500, Rect(.125, .75, .25, .1),
                                  positions=(TimedRect(1500, Rect(.25, .75, .5, .1)),))])
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1280, 'height': 1000})
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            wait_for(page, "() => document.querySelector('video').readyState >= 2")
            page.get_by_role('button', name='Xem mục').click()
            page.locator('#cleanupPreview').select_option('blur')
            effect = page.locator('#cleanupLayer .effect')
            effect.wait_for(state='visible')
            before = effect.bounding_box()
            page.locator('#cleanupStart').fill('1.6')
            page.locator('#cleanupEnd').fill('2.5')
            page.locator('video').evaluate('v => { v.currentTime = 2; }')
            wait_for(page, "() => !document.querySelector('video').seeking && document.querySelector('video').currentTime === 2")
            after = effect.bounding_box()
            self.assertAlmostEqual(after['width'] / before['width'], 2, places=2)
            self.assertAlmostEqual((after['x'] - before['x']) / before['width'], .5, places=2)
            page.locator('video').evaluate('v => { v.currentTime = 3.5; }')
            effect.wait_for(state='hidden')
            browser.close()

    def test_cleanup_cancels_region_drag_when_same_item_changes(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright
        from video_cleanup_plan import Item, Rect

        tmp = tempfile.TemporaryDirectory(prefix='editor_drag_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        item = Item('blur', 'content', 0, 5000, 'Vùng mẫu', 0, Rect(.1, .2, .3, .2), 'approved', 'blur')
        store.update(0, lambda plan: replace(plan, items=(item,)))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width':1280, 'height':1000})
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            page.locator('.cleanupClip').click()
            page.locator('#cleanupMoveRegion').click()
            box = page.locator('#cleanupLayer .region').bounding_box()
            x, y = box['x'] + box['width']/2, box['y'] + box['height']/2
            page.mouse.move(x, y)
            page.mouse.down()
            newer = replace(item, rect=Rect(.5, .2, .3, .2))
            with review.cleanup.io_lock:
                store.update(1, lambda plan: replace(plan, items=(newer,)))
            wait_for(page, "() => !document.querySelector('#cleanupLayer').classList.contains('moving')", timeout=4)
            page.mouse.move(x + 30, y)
            page.mouse.up()
            self.assertTrue(page.locator('#cleanupEdit').is_disabled())
            self.assertEqual(self.read_plan(review, store).items, (newer,))
            browser.close()

    def test_cleanup_page_discards_draft_only_after_confirmation(self):
        from dataclasses import replace
        from playwright.sync_api import sync_playwright
        from video_cleanup_plan import Item, Rect

        tmp = tempfile.TemporaryDirectory(prefix='editor_pages_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name), portrait=True)
        box = Rect(.1, .2, .3, .2)
        store.update(0, lambda plan: replace(plan, items=tuple(
            Item(f'item-{i}', 'content', 0 if not i else 1, 10 if not i else 5000,
                 'Mục mẫu', 1, box, 'approved', 'blur') for i in range(51))))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True, args=['--disable-features=OverlayScrollbar'])
            page = browser.new_page(viewport={'width':1280, 'height':1000})
            page.goto(review.url)
            page.locator('#cleanupToggle').click()
            page.locator('.cleanupClip').first.click()
            self.assertEqual(page.evaluate("""() => {
                const width = el => el.clientWidth;
                return ['#cleanupRuler', '.cleanupLane', '#cleanupTrimLane'].map(s => width(document.querySelector(s)));
            }""")[1:], [page.locator('#cleanupRuler').evaluate('el => el.clientWidth')] * 2)
            # The start handle must receive real pointer input even when both ends are near zero.
            start = page.locator('#cleanupTrimStart')
            start.scroll_into_view_if_needed()
            handle = start.bounding_box()
            x, y = handle['x'] + handle['width']/2, handle['y'] + handle['height']/2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 20, y)
            page.mouse.up()
            self.assertEqual(page.locator('#cleanupStart').input_value(), '00:00:00,009')
            self.assertEqual(page.locator('#cleanupEnd').input_value(), '00:00:00,010')
            page.locator('#cleanupEnd').fill('1.5')
            page.once('dialog', lambda dialog: dialog.dismiss())
            page.locator('#cleanupNext').click()
            self.assertIn('Trang 1', page.locator('#cleanupPage').inner_text())
            self.assertEqual(page.locator('#cleanupEnd').input_value(), '1.5')
            page.once('dialog', lambda dialog: dialog.accept())
            page.locator('#cleanupNext').click()
            wait_for(page, "() => document.querySelector('#cleanupPage').textContent.includes('Trang 2')")
            self.assertEqual(page.locator('#cleanupEnd').input_value(), '')
            self.assertTrue(page.locator('#cleanupAdd').is_disabled())
            self.assertEqual(self.read_plan(review, store).items[0].end_ms, 10)
            browser.close()
            review.close()

    def test_cleanup_batch_overlap_and_cancel_browser(self):
        from playwright.sync_api import sync_playwright
        tmp = tempfile.TemporaryDirectory(prefix='cleanup_review_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1280, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(review.url)
            self.assertTrue(page.get_by_text('Làm sạch video', exact=True).first.is_visible())
            page.get_by_text('Làm sạch video', exact=True).first.click()
            wait_for(page, "() => document.querySelector('video').readyState >= 2 && document.querySelectorAll('#cleanupItems li').length === 3")
            page.get_by_role('button', name='Xem mục').first.click()
            wait_for(page, "() => document.querySelector('#cleanupEvidence').naturalWidth > 0")
            self.assertEqual([i.action for i in self.read_plan(review, store).items if i.action], [])
            choices = page.locator('#cleanupItems input[type=checkbox]')
            choices.nth(0).check()
            choices.nth(1).check()
            cut = page.get_by_role('button', name='Tự cắt bỏ')
            messages = []
            def cancel(dialog):
                messages.append(dialog.message)
                dialog.dismiss()
            page.once('dialog', cancel)
            cut.click()
            self.assertIn('00:00:03,000', messages[0])
            self.assertIn('2 mục', messages[0])
            with review.cleanup.io_lock:
                self.assertEqual([i for i in self.read_plan(review, store).items if i.status == 'approved'], [])
            page.once('dialog', lambda dialog: dialog.accept())
            cut.click()
            wait_for(page, "() => document.querySelector('#cleanupSummary').textContent.includes('2 đã duyệt')")
            self.assertEqual([(i.id, i.status, i.action) for i in self.read_plan(review, store).items],
                             [('a', 'approved', 'cut'), ('b', 'approved', 'cut'), ('c', 'pending', None)])
            page.reload()
            page.get_by_text('Làm sạch video', exact=True).first.click()
            wait_for(page, "() => document.querySelector('#cleanupSummary').textContent.includes('2 đã duyệt')")
            self.assertEqual(errors, [])
            browser.close()

    def test_cleanup_codec_failure_keeps_subtitle_saves_available(self):
        from playwright.sync_api import sync_playwright
        tmp = tempfile.TemporaryDirectory(prefix='cleanup_review_')
        self.addCleanup(tmp.cleanup)
        review, store = self.cleanup_fixture(Path(tmp.name))
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/video', lambda route: route.fulfill(content_type='video/mp4', body=b'not a video'))
            page.goto(review.url)
            page.get_by_role('button', name='Làm sạch video').click()
            wait_for(page, "() => !!document.querySelector('video').error && !document.querySelector('#cleanupHelp').hidden")
            self.assertTrue(page.get_by_role('button', name='Quét toàn phim').is_disabled())
            page.get_by_role('button', name='Xem mục').first.click()
            self.assertTrue(page.locator('#cleanupEvidence').is_hidden())
            page.get_by_role('tab', name='Phụ đề').click()
            page.locator('#edit').fill('Vẫn sửa được phụ đề')
            page.get_by_role('button', name='Lưu câu', exact=True).click()
            wait_for(page, "() => document.querySelector('#saved').textContent.includes('1 lượt')")
            self.assertEqual(engine.read_srt(review.session.dest)[0].text, 'Vẫn sửa được phụ đề')
            self.assertTrue(all(i.status == 'pending' for i in self.read_plan(review, store).items))
            self.assertEqual(errors, [])
            browser.close()

    def test_video_audio_overlay_and_save(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory(prefix='video_review_') as tmp:
            root = Path(tmp)
            video = root / 'phim mau.mp4'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                'testsrc2=size=640x360:rate=24', '-f', 'lavfi', '-i',
                'sine=frequency=440:sample_rate=48000', '-t', '8',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                '-movflags', '+faststart', str(video),
            ], check=True)
            original_hash = hashlib.sha256(video.read_bytes()).hexdigest()
            zh = [engine.Cue(.2, 2, '你好'), engine.Cue(2.5, 4, '陆总')]
            vi = [engine.Cue(.2, 2, 'Chào cô'), engine.Cue(2.5, 4, 'Bản dịch')]
            source, auto = root / 'source.zh.srt', root / 'auto.vi.srt'
            engine.write_srt(source, zh)
            engine.write_srt(auto, vi)
            original_auto = auto.read_bytes()
            session = ManualSession(source, auto, zh, vi,
                read_srt=engine.read_srt,
                write_srt=lambda p, c: engine.write_srt(p, c, wrap=True),
                write_backup=engine.atomic_text)
            review = VideoReview(video, session, lambda: engine.project_lock(root), selected=1,duration=8,font_size=32)
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(channel='chrome', headless=True,
                                                args=['--autoplay-policy=no-user-gesture-required'])
                    page = browser.new_page(viewport={'width': 1280, 'height': 800})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(review.url)
                    wait_for(page, "() => document.querySelector('video').readyState>=2 && document.querySelector('#overlay').textContent==='Bản dịch'")
                    self.assertAlmostEqual(page.locator('video').evaluate('(v)=>v.currentTime'), 2.53, delta=.15)
                    box = page.locator('#overlay .caption')
                    initial_width = box.bounding_box()['width'] if box.count() else None
                    self.assertIsNotNone(initial_width, 'The Vietnamese overlay needs an inline background')
                    page.locator('#edit').fill('Giám đốc Lục, mời vào phòng họp.')
                    wait_for(page, "() => document.querySelector('#overlay').textContent==='Giám đốc Lục, mời vào phòng họp.'")
                    self.assertGreater(box.bounding_box()['width'], initial_width * 1.5)
                    self.assertLess(box.bounding_box()['width'], page.locator('#stage').bounding_box()['width'] * .8)
                    page.locator('#speed').select_option('1.1')
                    self.assertEqual(page.locator('video').evaluate('(v)=>v.playbackRate'), 1.1)
                    speed = page.locator('#speed')
                    self.assertEqual(max(speed.locator('option').evaluate_all('(opts)=>opts.map(o=>Number(o.value))')), 5)
                    speed.select_option('5')
                    self.assertEqual(page.locator('video').evaluate('(v)=>v.playbackRate'), 5)
                    page.locator('#speed').select_option('1')
                    self.assertTrue(page.get_by_text('cre: NVTB & Vmnghia', exact=True).is_visible())
                    page.locator('#edit').fill('Giám đốc Lục')
                    wait_for(page, "() => document.querySelector('#overlay').textContent==='Giám đốc Lục'")
                    # A decoded non-silent signal verifies the source audio, not just a volume control.
                    page.evaluate("""async () => {
                      const video = document.querySelector('video');
                      window.audioContext = new AudioContext();
                      const source = audioContext.createMediaElementSource(video);
                      window.analyser = audioContext.createAnalyser();
                      source.connect(analyser);
                      analyser.connect(audioContext.destination);
                      await audioContext.resume();
                    }""")
                    page.locator('#segment').click()
                    wait_for(page, """() => {
                      const v = document.querySelector('video');
                      const samples = new Float32Array(analyser.fftSize);
                      analyser.getFloatTimeDomainData(samples);
                      return !v.paused && v.currentTime > 2.5 && !v.muted &&
                             samples.some(x => Math.abs(x) > 0.005);
                    }""")
                    wait_for(page, "() => document.querySelector('video').paused && document.querySelector('video').currentTime>=4.1")
                    self.assertTrue(box.is_hidden(), 'The caption background must disappear between cues')
                    self.assertTrue(page.locator('#mask').is_hidden(), 'A full-width band is off by default')
                    page.locator('#cover').check()
                    self.assertEqual(page.locator('#mask').evaluate('(m)=>getComputedStyle(m).display'), 'block')
                    page.locator('#save').click()
                    wait_for(page, "() => document.querySelector('#saved').textContent.includes('1 lượt')")
                    self.assertEqual(engine.read_srt(session.dest)[1].text, 'Giám đốc Lục')
                    page.locator('#prev').click()
                    wait_for(page, "() => document.querySelector('#heading').textContent.startsWith('Câu 1 /') && document.querySelector('#overlay').textContent==='Chào cô'")
                    page.locator('#edit').fill('Xin chào')
                    page.locator('#saveNext').click()
                    wait_for(page, "() => document.querySelector('#heading').textContent.startsWith('Câu 2 /')")
                    page.locator('#loop').check()
                    page.locator('#segment').click()
                    wait_for(page, "() => !document.querySelector('video').paused && document.querySelector('video').currentTime>3.9")
                    wait_for(page, "() => !document.querySelector('video').paused && document.querySelector('video').currentTime<2.8")
                    page.locator('#play').click()
                    initial_size=page.locator('#overlay').evaluate('(e)=>parseFloat(getComputedStyle(e).fontSize)')
                    page.locator('#fontSize').evaluate("(e)=>{e.value='22';e.dispatchEvent(new Event('input'))}")
                    self.assertLess(page.locator('#overlay').evaluate('(e)=>parseFloat(getComputedStyle(e).fontSize)'),initial_size)
                    page.locator('#applyFont').click()
                    wait_for(page, "() => document.querySelector('#fontStatus').textContent.includes('22')")
                    self.assertEqual(review.font_size,22)
                    page.locator('#loop').uncheck()
                    page.locator('#prev').click()
                    wait_for(page, "() => document.querySelector('#heading').textContent.startsWith('Câu 1 /')")
                    page.locator('video').evaluate('(v)=>{v.pause();v.currentTime=3.2}')
                    wait_for(page, "() => Math.abs(document.querySelector('video').currentTime-3.2)<.02 && !document.querySelector('video').seeking")
                    page.locator('#splitCue').click()
                    self.assertEqual(page.locator('#splitAt').input_value(),'00:00:03,200')
                    page.locator('#splitLeft').fill('Giám đốc')
                    page.locator('#splitRight').fill('Lục')
                    page.locator('#dialogSave').click()
                    wait_for(page, "() => document.querySelector('#heading').textContent.startsWith('Câu 3 / 3') && document.querySelector('#overlay').textContent==='Lục'")
                    page.locator('#addCue').click()
                    page.locator('#insertStart').fill('00:00:02,100')
                    page.locator('#insertEnd').fill('00:00:02,400')
                    page.locator('#insertText').fill('Câu mới')
                    page.locator('#dialogSave').click()
                    wait_for(page, "() => document.querySelector('#heading').textContent.startsWith('Câu 2 / 4') && document.querySelector('#overlay').textContent==='Câu mới'")
                    page.locator('#endTime').fill('00:00:02,450')
                    page.locator('#save').click()
                    wait_for(page, "() => document.querySelector('#heading').textContent.includes('00:00:02,450')")
                    deleted_at=page.locator('video').evaluate('(v)=>v.currentTime')
                    page.once('dialog',lambda d:d.dismiss())
                    page.locator('#deleteCue').click()
                    self.assertIn('Câu 2 / 4',page.locator('#heading').inner_text())
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#deleteCue').click()
                    wait_for(page,"() => document.querySelector('#heading').textContent.startsWith('Câu 2 / 3') && document.querySelector('#overlay').textContent===''")
                    self.assertAlmostEqual(page.locator('video').evaluate('(v)=>v.currentTime'),deleted_at,delta=.02)
                    self.assertEqual(len(engine.read_srt(session.dest)),3)
                    page.locator('#undoDelete').click()
                    wait_for(page,"() => document.querySelector('#heading').textContent.startsWith('Câu 2 / 4') && document.querySelector('#overlay').textContent==='Câu mới'")
                    self.assertTrue(page.locator('#undoDelete').is_disabled())
                    page.once('dialog',lambda d:d.accept())
                    page.locator('#deleteCue').click()
                    wait_for(page,"() => document.querySelector('#heading').textContent.startsWith('Câu 2 / 3')")
                    page.locator('#addCue').click()
                    self.assertEqual(page.locator('#insertStart').input_value(),'00:00:02,100')
                    self.assertEqual(page.locator('#insertEnd').input_value(),'00:00:02,450')
                    page.locator('#insertText').fill('Câu thay thế')
                    page.locator('#dialogSave').click()
                    wait_for(page,"() => document.querySelector('#heading').textContent.startsWith('Câu 2 / 4') && document.querySelector('#overlay').textContent==='Câu thay thế'")
                    self.assertTrue(page.locator('#undoDelete').is_disabled())
                    page.locator('#finish').click()
                    wait_for(page, "() => document.querySelector('main').textContent.includes('Đã kết thúc phiên')")
                    self.assertTrue(review.finished.is_set())
                    self.assertFalse(errors, errors)
                    browser.close()
                self.assertEqual(engine.read_srt(session.dest), [
                    engine.Cue(.2,2,'Xin chào'),engine.Cue(2.1,2.45,'Câu thay thế'),
                    engine.Cue(2.5,3.2,'Giám đốc'),engine.Cue(3.2,4,'Lục')])
                self.assertEqual(auto.read_bytes(), original_auto)
                self.assertEqual(hashlib.sha256(video.read_bytes()).hexdigest(), original_hash)
                self.assertTrue(list(root.glob('manual-backup-*.srt')))
            finally:
                review.close()


if __name__ == '__main__':
    unittest.main()
