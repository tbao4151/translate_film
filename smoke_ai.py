"""Optional real AI smoke test on a user-owned local film; no fake model.
Run after setup and choose a section with clearly audible Mandarin dialogue.
"""
import argparse, dataclasses, sys
from pathlib import Path
import engine

def main():
    p=argparse.ArgumentParser(); p.add_argument('video',type=Path); p.add_argument('--start',type=float,default=0); p.add_argument('--seconds',type=int,default=30); p.add_argument('--whisper',default='small',choices=['tiny','base','small','medium','large-v3','turbo']); p.add_argument('--device',default='cpu',choices=['cpu','cuda']); p.add_argument('--translator',default='nllb',choices=['nllb','ollama']); p.add_argument('--ollama-model',default='qwen2.5:7b'); p.add_argument('--output',type=Path,default=Path.home()/'VietsubStudio'/'AI_smoke'); a=p.parse_args()
    engine.check_tools(); v=a.video.resolve(); dur,has_audio=engine.probe(v)
    if a.start<0 or not 5<=a.seconds<=120 or a.start>=dur or not has_audio: p.error('Select 5-120 seconds of a video with audio.')
    out=a.output.resolve(); out.mkdir(parents=True,exist_ok=True); clip=out/f'clip_{engine.digest([engine.file_id(v),a.start,a.seconds])}.mp4'; job=engine.Job(print,lambda progress,text:print(f'{progress:.1f}% {text}'))
    s=engine.Settings(str(out/'results'),whisper_model=a.whisper,whisper_device=a.device,translator=a.translator,ollama_model=a.ollama_model,mode='hard',chunk_minutes=1)
    engine.preflight(str(v),s,job)
    if not clip.exists():
        job.run(['ffmpeg','-v','error','-y','-ss',str(a.start),'-i',v,'-t',str(a.seconds),'-map','0:v:0','-map','0:a:0','-c:v','libx264','-vf','scale=-2:480','-c:a','aac',clip],quiet=True)
    root=engine.process_video(clip,s,job); meta=engine.load_json(root/'project.json'); zh=engine.read_srt(meta['zh']); vi=engine.read_srt(meta['vi']); assert len(zh)==len(vi) and len(vi)>0; assert Path(meta['rendered']).is_file()
    print('\n--- Sample real model output ---')
    for c,d in list(zip(zh,vi))[:10]: print(engine.timestamp(c.start),c.text,'=>',d.text)
    print('\nQC flags:',engine.quality_report(vi,meta['duration'])); print('PASS: models produced timed subtitles and encoded video.'); print('Human review still required for translation accuracy.'); print('Results:',root)
if __name__=='__main__':
    try: main()
    except Exception as e: print('FAIL:',e,file=sys.stderr); sys.exit(1)
