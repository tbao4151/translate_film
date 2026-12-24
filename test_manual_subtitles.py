from dataclasses import dataclass, asdict, replace
from pathlib import Path
import json
import tempfile
import unittest
from manual_subtitles import ManualSession, normalize


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def write(path, cues):
    Path(path).write_text(json.dumps([asdict(c) for c in cues], ensure_ascii=False), encoding='utf-8')


def read(path):
    return [Cue(**c) for c in json.loads(Path(path).read_text(encoding='utf-8'))]


def backup(path, text):
    Path(path).write_text(text, encoding='utf-8')


class ManualTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.zh = self.root/'auto.zh.srt'
        self.vi = self.root/'auto.vi.srt'
        self.dest = self.root/'edited.vi.srt'
        self.source = [Cue(i, i+.8, t) for i,t in enumerate(['你好','少爷','谢谢','再见'])]
        self.current = [replace(c,text=t) for c,t in zip(self.source,['Xin chào','少爷','Cảm ơn','[CHƯA DỊCH] 再见'])]
        write(self.zh,self.source); write(self.vi,self.current)
        self.original = self.vi.read_bytes()

    def session(self, **kwargs):
        args=dict(read_srt=read,write_srt=write,write_backup=backup); args.update(kwargs)
        return ManualSession(self.zh,self.vi,self.source,self.current,**args)

    def test_save_exact_row_and_timeline(self):
        s=self.session(); self.assertTrue(s.save(1,'Thiếu gia'))
        self.assertEqual(read(self.dest),[self.current[0],replace(self.current[1],text='Thiếu gia'),*self.current[2:]])
        self.assertEqual(self.vi.read_bytes(),self.original)
        self.assertEqual(s.rows(True),[3]); self.assertEqual(s.saved,1)

    def test_backup_once_and_reopen(self):
        s=self.session(); s.save(1,'Thiếu gia'); s.save(3,'Tạm biệt')
        self.assertEqual(s.backup.read_bytes(),self.original)
        self.assertEqual(len(list(self.root.glob('manual-backup-*.srt'))),1)
        current=read(self.dest)
        t=ManualSession(self.zh,self.dest,self.source,current,read_srt=read,write_srt=write,write_backup=backup)
        t.save(0,'Chào anh'); self.assertEqual(t.backup.read_bytes(),json.dumps([asdict(c) for c in current],ensure_ascii=False).encode())
        self.assertEqual(t.rows(True),[]); self.assertEqual(self.vi.read_bytes(),self.original)

    def test_unchanged_and_empty(self):
        s=self.session(); self.assertFalse(s.save(0,' Xin chào '))
        with self.assertRaises(ValueError): s.save(0,'\n ')
        self.assertIsNone(s.backup); self.assertFalse(self.dest.exists())

    def test_numeric_and_unicode_allowed(self):
        s=self.session(); s.save(1,'2026'); self.assertEqual(read(self.dest)[1].text,'2026')
        s.save(0,'a\u0301\n  em'); self.assertEqual(read(self.dest)[0].text,'á em')

    def test_exact_context_and_unmatched_source(self):
        s=self.session(); self.assertEqual(s.chinese(1),'少爷')
        text=s.context(1,str); self.assertIn('Câu 2 (CẦN SỬA)',text); self.assertIn('Trung: 你好',text); self.assertIn('Việt: Cảm ơn',text)
        self.current[1]=replace(self.current[1],start=1.1); write(self.vi,self.current)
        s=self.session(); self.assertEqual(s.chinese(1),''); self.assertIn('Không có câu Trung khớp',s.context(1,str))
        s.save(1,'Thiếu gia'); self.assertEqual(read(self.dest)[1].start,1.1)

    def test_external_edit_refused(self):
        s=self.session(); s.save(1,'Thiếu gia'); self.dest.write_text('external',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Bản biên tập đã thay đổi'): s.save(3,'Tạm biệt')
        self.assertEqual(self.dest.read_text(encoding='utf-8'),'external')

    def test_external_source_and_auto_refused(self):
        s=self.session(); self.zh.write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'nguồn đã thay đổi'): s.save(1,'Thiếu gia')
        write(self.zh,self.source); self.vi.write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'tự động đã thay đổi'): s.save(1,'Thiếu gia')
        self.assertFalse(self.dest.exists())

    def test_snapshot_conflict(self):
        write(self.dest,self.current)
        with self.assertRaisesRegex(ValueError,'bản biên tập mới'): self.session()
        self.dest.unlink(); write(self.vi,[replace(self.current[0],text='Changed'),*self.current[1:]])
        with self.assertRaisesRegex(ValueError,'đã thay đổi'): self.session()

    def test_failed_save_does_not_mutate_session(self):
        def fail(*args): raise OSError('disk full')
        s=self.session(write_srt=fail)
        with self.assertRaises(OSError): s.save(1,'Thiếu gia')
        self.assertEqual(s.cues,self.current); self.assertEqual(s.saved,0); self.assertFalse(self.dest.exists())

    def test_no_source_and_bad_index(self):
        s=ManualSession(None,self.vi,[],self.current,read_srt=read,write_srt=write,write_backup=backup)
        self.assertEqual(s.chinese(0),''); s.save(0,'Chào'); self.assertEqual(read(self.dest)[0].text,'Chào')
        for i in (-1,4,True):
            with self.assertRaises(ValueError): s.save(i,'x')

    def test_timeline_changes_preserve_source_and_realign(self):
        s=self.session()
        original_source=self.zh.read_bytes()
        self.assertEqual(s.edit_timeline('split',{'index':0,'at':400,'left':'Xin','right':'chào'},4),1)
        self.assertEqual(s.chinese(0),'')
        self.assertEqual(s.chinese(1),'')
        self.assertEqual(s.chinese(2),'少爷')
        self.assertEqual(s.edit_timeline('insert',{'start':800,'end':950,'text':'Thêm'},4),2)
        self.assertEqual(s.edit_timeline('retime',{'index':2,'start':850,'end':1000,'text':'Thêm sửa'},4),2)
        self.assertEqual(read(self.dest),s.cues)
        self.assertEqual(self.zh.read_bytes(),original_source)
        self.assertEqual(self.vi.read_bytes(),self.original)
        self.assertEqual(s.backup.read_bytes(),self.original)
        self.assertEqual(s.saved,3)

    def test_timeline_external_change_and_write_failure(self):
        s=self.session()
        s.edit_timeline('split',{'index':0,'at':400,'left':'Xin','right':'chào'},4)
        before=list(s.cues)
        self.dest.write_text('external',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Bản biên tập đã thay đổi'):
            s.edit_timeline('insert',{'start':800,'end':950,'text':'Thêm'},4)
        self.assertEqual(s.cues,before)
        self.assertEqual(s.saved,1)
        self.dest.unlink()
        def fail(*args): raise OSError('disk full')
        s=self.session(write_srt=fail)
        with self.assertRaises(OSError):
            s.edit_timeline('split',{'index':0,'at':400,'left':'Xin','right':'chào'},4)
        self.assertEqual(s.cues,self.current)
        self.assertEqual(s.saved,0)
        self.assertFalse(self.dest.exists())

    def test_delete_and_undo_preserve_cues_and_original(self):
        s=self.session()
        before=list(s.cues)
        source=self.zh.read_bytes()
        self.assertEqual(s.edit_timeline('delete',{'index':1},4),1)
        self.assertEqual(s.cues,[before[0],*before[2:]])
        self.assertEqual(read(self.dest),s.cues)
        self.assertEqual(s.last_deleted,(1,before[1]))
        self.assertEqual(s.chinese(1),self.source[2].text)
        self.assertEqual(s.edit_timeline('undo_delete',{},4),1)
        self.assertEqual(s.cues,before)
        self.assertIsNone(s.last_deleted)
        self.assertEqual(s.saved,2)
        self.assertEqual(self.zh.read_bytes(),source)
        self.assertEqual(self.vi.read_bytes(),self.original)
        self.assertEqual(s.backup.read_bytes(),self.original)

    def test_delete_last_and_undo_after_edit_rejected(self):
        s=self.session()
        for _ in range(len(s.cues)-1):
            s.edit_timeline('delete',{'index':0},4)
        before=list(s.cues)
        revision=s.saved
        with self.assertRaisesRegex(ValueError,'câu cuối cùng'):
            s.edit_timeline('delete',{'index':0},4)
        self.assertEqual(s.cues,before)
        self.assertEqual(s.saved,revision)
        self.assertTrue(s.save(0,'Câu thay thế'))
        self.assertIsNone(s.last_deleted)
        with self.assertRaises(ValueError):
            s.edit_timeline('undo_delete',{},4)
