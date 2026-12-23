"""Load real detector and recognizer in the isolated CUDA environment."""
import sys
import numpy as np
import cv2
from ocr_runtime import build_ocr


def main():
    image=np.zeros((100,640,3),dtype=np.uint8)
    cv2.putText(image,'OCR GPU 123',(70,65),cv2.FONT_HERSHEY_SIMPLEX,1.4,(255,255,255),3,cv2.LINE_AA)
    ocr=build_ocr(4,'cuda')
    ocr(image,use_det=True,use_cls=False,use_rec=False)
    result=ocr(image,use_det=False,use_cls=False,use_rec=True)
    if getattr(result,'txts',None) is None or len(result.txts)==0: raise RuntimeError('GPU recognizer returned no text')
    print('GPU OCR probe OK:',result.txts)

if __name__=='__main__':
    try: main()
    except Exception as e: print('GPU OCR probe FAILED:',e,file=sys.stderr); sys.exit(1)
