from pathlib import Path
import os
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')

class Settings:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.data = self.root / 'data'
        self.data.mkdir(exist_ok=True)
        self.login = os.getenv('ADMIN_LOGIN', 'admin')
        self.password = os.getenv('ADMIN_PASSWORD', '')
        self.phone_host = os.getenv('PHONE_HOST', 'localhost')
        # Explicit public frontend only. Local HTTPS and private-network checks
        # remain in force at the laptop; the tunnel connects over loopback TLS.
        self.frontend_origin = os.getenv('PUBLIC_FRONTEND_ORIGIN', '').rstrip('/')
        self.backend_origin = os.getenv('PUBLIC_BACKEND_ORIGIN', '').rstrip('/')
        if self.backend_origin:
            from urllib.parse import urlsplit
            url=urlsplit(self.backend_origin)
            if url.scheme!='https' or not url.netloc or url.path or url.query or url.fragment or url.username or url.password:
                raise ValueError('PUBLIC_BACKEND_ORIGIN must be one HTTPS origin')
        if self.frontend_origin:
            from urllib.parse import urlsplit
            url=urlsplit(self.frontend_origin)
            if url.scheme!='https' or not url.netloc or url.path or url.query or url.fragment or url.username or url.password:
                raise ValueError('PUBLIC_FRONTEND_ORIGIN must be one HTTPS origin')
        self.port = int(os.getenv('PORT', '8443'))
        self.model = os.getenv('MODEL_NAME', 'buffalo_l')
        if self.model not in {'buffalo_l', 'antelopev2', 'adaface_ir50_webface4m'}:
            raise ValueError('MODEL_NAME: buffalo_l, antelopev2 or adaface_ir50_webface4m')
        self.det_size = int(os.getenv('DET_SIZE', '960'))
        if self.det_size not in {640, 960, 1280}:
            raise ValueError('DET_SIZE: 640, 960 or 1280')
        self.tiling = os.getenv('TILING', 'false').lower() == 'true'
        self.det_rectangular = os.getenv('DETECTOR_RECTANGULAR', 'true').lower() == 'true'
        self.gpu = os.getenv('USE_GPU', 'false').lower() == 'true'
        self.threads = max(1, min(8, int(os.getenv('ORT_THREADS', '4'))))
        self.threshold = float(os.getenv('MATCH_THRESHOLD', '.48'))
        self.margin = float(os.getenv('MATCH_MARGIN', '.08'))
        self.duplicate = float(os.getenv('DUPLICATE_WARN_THRESHOLD', '.55'))
        self.enroll_size = int(os.getenv('MIN_FACE_SIZE_ENROLL', '80'))
        self.observe_size = int(os.getenv('MIN_FACE_SIZE_OBSERVE', '50'))
        self.enroll_score = float(os.getenv('DET_SCORE_ENROLL', '.75'))
        self.observe_score = float(os.getenv('DET_SCORE_OBSERVE', '.5'))
        self.enroll_blur = float(os.getenv('BLUR_MIN_ENROLL', '35'))
        self.observe_blur = float(os.getenv('BLUR_MIN_OBSERVE', '8'))
        self.brightness = float(os.getenv('BRIGHTNESS_MIN', '30'))
        self.hold = float(os.getenv('TRACK_HOLD_SECONDS', '3'))
        self.cooldown = float(os.getenv('EVENT_COOLDOWN_SECONDS', '60'))
        self.max_bytes = int(os.getenv('MAX_UPLOAD_BYTES', '6000000'))
        self.max_width = int(os.getenv('MAX_FRAME_WIDTH', '3840'))
        self.yaw_step = float(os.getenv('YAW_STEP_DEG','10'))
        self.pitch_step = float(os.getenv('PITCH_STEP_DEG','8'))
        self.enroll_hold = float(os.getenv('ENROLL_HOLD_SECONDS','0.4'))
        self.enroll_ttl = int(os.getenv('ENROLL_TTL_SECONDS', '600'))
        self.db_path = self.data / 'camera.sqlite3'
        self.absence_grace = max(60,float(os.getenv('ABSENCE_GRACE_SECONDS','900')))
        self.presence_lost = max(3,float(os.getenv('PRESENCE_LOST_SECONDS','10')))
        self.camera_timeout = max(10,float(os.getenv('ATTENDANCE_CAMERA_TIMEOUT_SECONDS','30')))
        self.push_enabled=os.getenv('PUSH_ENABLED','true').lower()=='true'
        self.push_subject=os.getenv('PUSH_SUBJECT','mailto:admin@qatysai.local')

