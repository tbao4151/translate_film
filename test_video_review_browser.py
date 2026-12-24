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
