"""Optional CUDA OCR in a separate worker interpreter.
Provider detection alone does not prove a model session actually uses CUDA.
"""
from pathlib import Path
import os
import sys

GPU_ENV = '.venv-ocr-gpu'
CUDA_PROVIDER = 'CUDAExecutionProvider'


def gpu_python(root=None):
    root=Path(root) if root else Path(__file__).resolve().parent
    return root/GPU_ENV/('Scripts/python.exe' if os.name=='nt' else 'bin/python')


def configure_cuda(ort, log=print):
    if CUDA_PROVIDER not in ort.get_available_providers():
        raise RuntimeError('GPU OCR: CUDAExecutionProvider is unavailable; run setup_ocr_gpu.bat')
    if hasattr(ort,'preload_dlls'):
        ort.preload_dlls()
    # Dedicated OCR process only. Guard each actual RapidOCR ORT session
    # against the provider's silent CPU-only initialization/run fallback.
    original=ort.InferenceSession
    if getattr(original,'_vietsub_cuda_guard',False): return
    class CheckedSession(original):
        _vietsub_cuda_guard=True
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            self._check_provider()
            self.disable_fallback()
            log('GPU OCR session verified: '+', '.join(self.get_providers()))
        def _check_provider(self):
            if not self.get_providers() or self.get_providers()[0]!=CUDA_PROVIDER:
                raise RuntimeError('GPU OCR: model session fell back to CPU; check CUDA/cuDNN and VRAM')
        def run(self,*args,**kwargs):
            self._check_provider()
            output=super().run(*args,**kwargs)
            self._check_provider()
            return output
    ort.InferenceSession=CheckedSession


def build_ocr(threads=4,device='cpu'):
    if device not in ('cpu','cuda'): raise ValueError('Invalid OCR device')
    import cv2
    cv2.setNumThreads(1)
    params={'Global.use_cls':False,'EngineConfig.onnxruntime.intra_op_num_threads':threads,
            'EngineConfig.onnxruntime.inter_op_num_threads':1}
    if device=='cuda':
        import onnxruntime as ort
        configure_cuda(ort,lambda s:print(s,flush=True))
        params.update({'EngineConfig.onnxruntime.use_cuda':True,
                       'EngineConfig.onnxruntime.cuda_ep_cfg.cudnn_conv_algo_search':'HEURISTIC',
                       'EngineConfig.onnxruntime.cuda_ep_cfg.arena_extend_strategy':'kSameAsRequested'})
    # Import after the guard; RapidOCR binds InferenceSession at import time.
    from rapidocr import RapidOCR
    return RapidOCR(params=params)
