"""SCRFD detection + ArcFace or AdaFace ONNX recognition; images stay local.

SCRFD decoding follows the InsightFace MIT implementation (Jia Guo).
Weights have a separate non-commercial research license, see MODEL_LICENSE.md.
"""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import json
import math, time
import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

@dataclass
class Face:
    bbox: np.ndarray
    landmarks: np.ndarray
    score: float
    embedding: np.ndarray | None = None
    quality: dict | None = None

def iou(a,b):
    x1,y1=np.maximum(a[:2],b[:2]); x2,y2=np.minimum(a[2:],b[2:])
    inter=max(0,float(x2-x1))*max(0,float(y2-y1))
    area=lambda box:max(0,float(box[2]-box[0]))*max(0,float(box[3]-box[1]))
    return inter/max(1e-8,area(a)+area(b)-inter)

def nms(faces, threshold=.4):
    result=[]
    for face in sorted(faces,key=lambda f:f.score,reverse=True):
        if all(iou(face.bbox,old.bbox)<=threshold for old in result):
            result.append(face)
    return result

def decode_frame(content, settings):
    if not content or len(content)>settings.max_bytes:
        raise ValueError('Слишком большой кадр')
    try:
        with Image.open(BytesIO(content)) as original:
            if original.width*original.height>16_000_000:
                raise ValueError('Слишком большое разрешение')
            image=ImageOps.exif_transpose(original).convert('RGB')
            if max(image.size)>settings.max_width:
                image.thumbnail((settings.max_width,settings.max_width),Image.Resampling.LANCZOS)
            return np.asarray(image)[:,:,::-1].copy()
    except (OSError,Image.DecompressionBombError) as e:
        raise ValueError('Не удалось прочитать кадр') from e

class Vision:
    def __init__(self, settings):
        self.settings=settings
        root=settings.data/'models'
        self.adaface=settings.model=='adaface_ir50_webface4m'
        detector_model='buffalo_l' if self.adaface else settings.model
        det=root/detector_model/('det_10g.onnx' if detector_model=='buffalo_l' else 'scrfd_10g_bnkps.onnx')
        rec=root/settings.model/('adaface.onnx' if self.adaface else 'w600k_r50.onnx' if settings.model=='buffalo_l' else 'glintr100.onnx')
        for file in (det,rec):
            if not file.is_file():
                command='scripts/setup_adaface.py' if self.adaface else 'scripts/setup.py --model '+settings.model
                raise RuntimeError('Модель не установлена. Запустите '+command)
        self.rec_channels='RGB'
        if self.adaface:
            manifest=json.loads((rec.parent/'manifest.json').read_text(encoding='utf-8'))
            self.rec_channels=manifest['channels']
            if self.rec_channels not in {'BGR','RGB'}:raise RuntimeError('Invalid AdaFace color space')
        options=ort.SessionOptions()
        options.intra_op_num_threads=settings.threads
        options.inter_op_num_threads=1
        options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        # Legacy detector files have 640-sized output metadata but dynamic actual outputs.
        options.log_severity_level=3
        providers=['CPUExecutionProvider']
        if settings.gpu and 'CUDAExecutionProvider' in ort.get_available_providers():
            providers=['CUDAExecutionProvider',*providers]
        self.det=ort.InferenceSession(str(det),sess_options=options,providers=providers)
        self.rec=ort.InferenceSession(str(rec),sess_options=options,providers=providers)
        self.providers=self.det.get_providers()
        self.anchors={}
        self.det_input=self.det.get_inputs()[0].name
        self.rec_input=self.rec.get_inputs()[0].name
        self.outputs=[o.name for o in self.det.get_outputs()]
        if len(self.outputs)!=9:
            raise RuntimeError('Expected SCRFD model with 5 landmarks / 9 outputs')
        self.template=np.array([[38.2946,51.6963],[73.5318,51.5014],[56.0252,71.7366],[41.5493,92.3655],[70.7299,92.2041]],dtype=np.float32)

    def detect(self, image, size=None):
        size=size or self.settings.det_size
        h,w=image.shape[:2]; scale=min(size/w,size/h)
        rh,rw=max(1,round(h*scale)),max(1,round(w*scale))
        # SCRFD supports dynamic H/W. Keep exactly the same image scale but
        # avoid inferring on a large unused black area for portrait/landscape.
        # Multiples of 32 preserve feature-pyramid shapes at all three strides.
        ph,pw=(((rh+31)//32)*32,((rw+31)//32)*32) if self.settings.det_rectangular else (size,size)
        padded=np.zeros((ph,pw,3),dtype=np.uint8)
        padded[:rh,:rw]=cv2.resize(image,(rw,rh))
        blob=cv2.dnn.blobFromImage(padded,1/128,(pw,ph),(127.5,)*3,swapRB=True)
        outputs=self.det.run(self.outputs,{self.det_input:blob})
        faces=[]
        for index,stride in enumerate([8,16,32]):
            scores=outputs[index].reshape(-1)
            distances=outputs[index+3].reshape(-1,4)*stride
            offsets=outputs[index+6].reshape(-1,5,2)*stride
            key=(ph,pw,stride)
            if key not in self.anchors:
                centers=np.stack(np.mgrid[:ph//stride,:pw//stride][::-1],axis=-1).reshape(-1,2)*stride
                self.anchors[key]=np.repeat(centers,2,axis=0).astype(np.float32)
            centers=self.anchors[key]
            for i in np.flatnonzero(scores>=self.settings.observe_score):
                c=centers[i];d=distances[i]
                box=np.array([c[0]-d[0],c[1]-d[1],c[0]+d[2],c[1]+d[3]],np.float32)/scale
                box[[0,2]]=np.clip(box[[0,2]],0,w);box[[1,3]]=np.clip(box[[1,3]],0,h)
                if box[2]>box[0] and box[3]>box[1]:
                    faces.append(Face(box,(centers[i]+offsets[i])/scale,float(scores[i])))
        return nms(faces)

    def detect_all(self,image,size=None,tiling=None):
        faces=self.detect(image,size)
        if self.settings.tiling if tiling is None else tiling:
            h,w=image.shape[:2]
            for y1,y2 in [(0,round(h*.6)),(round(h*.4),h)]:
                for x1,x2 in [(0,round(w*.6)),(round(w*.4),w)]:
                    for face in self.detect(image[y1:y2,x1:x2],size):
                        face.bbox+=np.array([x1,y1,x1,y1]);face.landmarks+=np.array([x1,y1]);faces.append(face)
        return nms(faces)

    def align(self,image,face):
        matrix,_=cv2.estimateAffinePartial2D(face.landmarks,self.template,method=cv2.LMEDS)
        if matrix is None:
            raise ValueError('Не удалось выровнять лицо')
        return cv2.warpAffine(image,matrix,(112,112),borderValue=0)

    def describe(self,image,face,embed=True):
        crop=self.align(image,face)
        gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
        left,right,nose=face.landmarks[:3]
        axis=right-left; axis2=float(axis@axis)
        # A five-landmark pose proxy, not calibrated physical degrees. No left/right claim.
        yaw_proxy=float(((nose-left)@axis/max(axis2,1e-6)-.5)*90)
        eyes=(left+right)/2;mouth=np.mean(face.landmarks[3:5],axis=0)
        vertical=mouth-eyes
        pitch_proxy=float(((nose-eyes)@vertical/max(float(vertical@vertical),1e-6)-.5)*90)
        face.quality={'det_score':round(face.score,3),'width_px':round(float(face.bbox[2]-face.bbox[0]),1),
                      'blur':round(float(cv2.Laplacian(gray,cv2.CV_64F).var()),1),
                      'brightness':round(float(gray.mean()),1),'pose_proxy':round(yaw_proxy,1),'pitch_proxy':round(pitch_proxy,1)}
        if embed:
            # The author's CVLFace weights use RGB; older AdaFace weights use BGR.
            # Follow the verified installation manifest, not the architecture name.
            blob=cv2.dnn.blobFromImage(crop,1/127.5,(112,112),(127.5,)*3,swapRB=self.rec_channels=='RGB')
            vector=self.rec.run(None,{self.rec_input:blob})[0].reshape(-1).astype(np.float32)
            face.embedding=vector/max(float(np.linalg.norm(vector)),1e-8)
        return face

    def quality_reason(self, face, enroll=False):
        q=face.quality;s=self.settings
        if q['width_px']<(s.enroll_size if enroll else s.observe_size):return 'Слишком далеко, подойдите ближе'
        if q['det_score']<(s.enroll_score if enroll else s.observe_score):return 'Лицо видно недостаточно хорошо'
        if q['brightness']<s.brightness:return 'Слишком темно, добавьте света'
        if q['brightness']>240:return 'Лицо пересвечено, измените освещение'
        if q['blur']<(s.enroll_blur if enroll else s.observe_blur):return 'Кадр размытый, не двигайтесь'
        return ''

    def enrollment_face(self,image):
        faces=self.detect_all(image)
        if not faces:raise ValueError('Лицо не найдено')
        largest=max(faces,key=lambda f:float(f.bbox[2]-f.bbox[0]))
        significant=[f for f in faces if f.bbox[2]-f.bbox[0]>=(largest.bbox[2]-largest.bbox[0])*.4]
        if len(significant)>1:raise ValueError('В кадре должен быть один человек')
        face=self.describe(image,largest)
        reason=self.quality_reason(face,True)
        if reason:raise ValueError(reason)
        return face
