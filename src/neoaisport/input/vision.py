"""Nguồn 'điểm cơ thể' cho game thị giác — TỐI ƯU cho NEO ARM + cảm giác chơi.

Hai backend, cùng một giao diện `read() → (bg_surface | None, points)`:

  • **mediapipe** — HandLandmarker / PoseLandmarker. Chính xác (21 điểm bàn tay,
    33 khớp cơ thể) nhưng **312–650ms/khung trên NEO One** (Cortex-A53).
  • **opencv** — MotionDetector (4,1ms, bàn tay) / PresenceDetector (26,4ms, cả người).
    Chỉ cho *một điểm mỗi người*, đủ cho game chỉ cần biết "tay/đầu đang ở đâu",
    và nhanh hơn 12–76×.

`auto` chọn opencv trên ARM, mediapipe ở nơi khác; env `NEOAISPORT_VISION` ghi đè.
Số đo và lý do: `docs/NeoAiSport-Perf.md`.

Tối ưu chung cho cả 3 game:
  • Bắt webcam 640×480 + cv2.resize (nhẹ CPU hơn smoothscale).
  • Camera + nhận diện chạy LUỒNG RIÊNG; luồng nhận diện được **ghim vào nửa core trên**
    để vòng lặp vẽ không bị đói CPU (đây là nguyên nhân 'giật').
  • Làm mượt điểm (EMA) + giữ vị trí ~0.13s khi mất nhận diện → hết giật.
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np
import pygame

from neoaisport import config as C

_ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
_HAND_MODEL = os.path.join(_ASSETS, "hand_landmarker.task")
_POSE_MODEL = os.path.join(_ASSETS, "pose_landmarker_lite.task")

CAP_W, CAP_H = 640, 480     # độ phân giải bắt (nhẹ cho ARM); toạ độ chuẩn hoá nên không lệch
EMA = 0.25                  # hệ số làm mượt (cao = bám nhanh, thấp = mượt)
HOLD_FRAMES = 16            # giữ vị trí khi mất nhận diện thoáng qua (~1,1s ở 14fps)
WORK_W, WORK_H = 320, 240   # khung làm việc của backend opencv
PRESENCE_WARMUP = 8         # số khung MOG2 học nền trước khi được phép báo có người
MAX_FOREGROUND = 0.50       # tiền cảnh phủ quá ngần này = camera xê dịch/đèn đổi, không phải người


# ─────────────────────────── tiện ích thuần (test được) ───────────────────────────

def boxes_to_points(boxes, src_w, src_h, max_points):
    """(x, y, w, h) ở khung làm việc → tâm hộp trong hệ toạ độ game C.W×C.H, hộp lớn trước."""
    ranked = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)[:max_points]
    return [((x + w / 2) / src_w * C.W, (y + h / 2) / src_h * C.H) for x, y, w, h in ranked]


def darken(rgb, alpha=None, beta=None):
    """Làm tối nền camera ngay trên mảng ảnh — rẻ hơn blit lớp mờ RGBA toàn màn 7×."""
    import cv2
    a = C.BG_DARKEN if alpha is None else alpha
    b = C.BG_LIFT if beta is None else beta
    return cv2.convertScaleAbs(rgb, alpha=a, beta=b)


def vision_cores(cpu_count=None, override=None):
    """Tập core dành cho luồng thị giác (nửa trên). None = máy quá ít core, không ghim."""
    raw = override if override is not None else os.environ.get("NEOAISPORT_VISION_CORES", "")
    parts = str(raw).replace(",", " ").split()
    if parts:
        return {int(x) for x in parts}
    n = cpu_count or os.cpu_count() or 1
    return set(range(n // 2, n)) if n >= 4 else None


def pin_vision_thread():
    """Ghim luồng đang chạy vào các core thị giác. Trả về tập core đã ghim, hoặc None."""
    cores = vision_cores()
    if not cores or not hasattr(os, "sched_setaffinity"):
        return None
    try:
        os.sched_setaffinity(0, cores)
        return cores
    except OSError:
        return None


def resolve_backend(name=None, is_arm=None):
    """'auto' → 'opencv' trên ARM, 'mediapipe' ở nơi khác."""
    backend = (name or os.environ.get("NEOAISPORT_VISION") or "auto").lower()
    if backend != "auto":
        return backend
    if is_arm is None:
        is_arm = C.IS_ARM
    return "opencv" if is_arm else "mediapipe"


# ─────────────────────────── bộ nhận diện opencv ───────────────────────────

class MotionDetector:
    """Bám các vùng chuyển động lớn nhất = bàn tay đang vẫy. ~4,1ms/khung trên NEO One.

    Khác-khung thuần **mất dấu vật đứng yên sau ~0,1s** (đo: 0/208 khung — xem
    `docs/NeoAiSport-Perf.md` §6b), làm Đỡ Bóng mất tay khi người chơi giơ tay chờ bóng.
    Nên ta giữ thêm một **vết nhiệt**: chuyển động nạp vào tức thì rồi nguội dần, và chỉ
    dùng tới nó khi khung hiện tại không còn chuyển động — nhờ vậy không bị trễ khi tay
    đang di chuyển, mà tay dừng lại vẫn giữ được ~1,2s (ở ~15fps).
    """

    def __init__(self, max_points=2, work=(WORK_W, WORK_H), thresh=16, min_area=1500,
                 decay=0.94, warm=0.35):
        import cv2
        self.cv2 = cv2
        self.n, self.work, self.thresh, self.min_area = max_points, work, thresh, min_area
        self.decay, self.warm = decay, warm
        self.prev = None
        self.heat = None

    def _boxes(self, mask):
        cv2 = self.cv2
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        return [cv2.boundingRect(c) for c in cnts if cv2.contourArea(c) >= self.min_area]

    def __call__(self, rgb):
        cv2 = self.cv2
        gray = cv2.cvtColor(cv2.resize(rgb, self.work), cv2.COLOR_RGB2GRAY)
        gray = cv2.GaussianBlur(gray, (7, 7), 0)
        prev, self.prev = self.prev, gray
        if prev is None:
            self.heat = np.zeros(gray.shape, np.float32)
            return []
        diff = cv2.absdiff(gray, prev)
        _, mask = cv2.threshold(diff, self.thresh, 255, cv2.THRESH_BINARY)
        mask = cv2.dilate(mask, None, iterations=2)
        self.heat = np.maximum(self.heat * self.decay, mask.astype(np.float32) / 255.0)
        boxes = self._boxes(mask)
        if not boxes:                       # tay đứng yên → dùng vết nhiệt còn ấm
            boxes = self._boxes((self.heat > self.warm).astype(np.uint8) * 255)
        return boxes_to_points(boxes, self.work[0], self.work[1], self.n)


class PresenceDetector:
    """Bám NGƯỜI đang có mặt (MOG2 trừ nền) — không cần họ chuyển động. ~26,4ms/khung.

    Thay `FaceDetector` (Haar frontal-face). Haar **chết từ ±5–10° nghiêng** trong khi
    nghiêng người CHÍNH LÀ cơ chế của Hứng Mưa; MOG2 bám tốt tới 40° và giữ được người
    đứng yên. Xem `docs/NeoAiSport-Perf.md` §6b.

    `learning_rate` phải RẤT nhỏ. Người chơi **luôn đã đứng trong khung** trước khi lượt
    bắt đầu — đó mới là ca thật, chứ không phải ca "nền trống rồi người bước vào". Học nền
    nhanh thì MOG2 nuốt luôn họ vào nền. Đo trên NEO One với người thật, 22 giây:

    | learning_rate | bám được | số lần mất dấu | lần dài nhất |
    |---|---|---|---|
    | 0,001  | 75,0%  | 5 | **4,63 s** — hỏng game |
    | 0,0001 | 100,0% | 0 | 0,00 s |

    Vẫn cố tình KHÔNG khoá nền hẳn (learningRate=0): khoá hẳn thì một thay đổi nền thật
    (đổi ánh sáng, dịch ghế) sẽ dính lại vĩnh viễn thành 'người' ma.
    """

    def __init__(self, max_points=2, work=(WORK_W, WORK_H), min_area=800,
                 learning_rate=0.0001, head_frac=0.15, warmup=PRESENCE_WARMUP,
                 max_foreground=MAX_FOREGROUND):
        import cv2
        self.cv2 = cv2
        self.n, self.work, self.min_area = max_points, work, min_area
        self.lr, self.head_frac = learning_rate, head_frac
        self._kernel = np.ones((5, 5), np.uint8)
        self._warmup_frames = warmup
        self.max_foreground = max_foreground
        self._reset()

    def _reset(self):
        self.sub = self.cv2.createBackgroundSubtractorMOG2(
            history=200, varThreshold=25, detectShadows=False)
        self._warmup = self._warmup_frames

    def __call__(self, rgb):
        cv2 = self.cv2
        mask = self.sub.apply(cv2.resize(rgb, self.work), learningRate=self.lr)
        if self._warmup > 0:
            # Khung đầu tiên MOG2 chưa có mô hình nền nên coi CẢ CẢNH là tiền cảnh và
            # báo một 'người' ma. Đo trên NEO One: đúng 1/60 khung — nhưng cơ chế giữ
            # 8 khung ở `_smooth` kéo dài nó ~0,5s, đủ để rổ Hứng Mưa nhảy sang chỗ
            # sai và bắt nhầm giọt ngay đầu lượt.
            self._warmup -= 1
            return []
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._kernel)
        if float((mask > 0).mean()) > self.max_foreground:
            # Cả khung là tiền cảnh: camera bị xê dịch, hoặc đèn bật/tắt. Nếu cứ dùng thì
            # vùng phủ kín khung cho ra điểm ĐÚNG GIỮA và rổ đứng chết ở đó (đo trên NEO:
            # x đứng nguyên 450,0 suốt 445 lần). Bỏ mô hình nền cũ và học lại từ đầu.
            self._reset()
            return []
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        boxes = [cv2.boundingRect(c) for c in cnts if cv2.contourArea(c) >= self.min_area]
        boxes = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)[:self.n]
        sw, sh = self.work
        # điểm ĐẦU = giữa-trên của vùng, khớp với landmark mũi mà PoseCamera vẫn trả về
        return [((x + w / 2) / sw * C.W, (y + h * self.head_frac) / sh * C.H)
                for x, y, w, h in boxes]


def opencv_detector_for(kind, count):
    """kind → bộ nhận diện opencv tương ứng."""
    if kind == "hand":
        return MotionDetector(max_points=count)
    if kind == "pose":
        return PresenceDetector(max_points=count)
    raise ValueError(f"backend opencv chưa hỗ trợ kind={kind!r}")


# ─────────────────────────── nguồn điểm ───────────────────────────

def _camera_candidates(cam: int | None) -> list[int]:
    """Danh sách index camera cần thử. cam cố định > env NEOAISPORT_CAM > các /dev/video* CÓ THẬT."""
    if cam is not None:
        return [cam]
    env = os.environ.get("NEOAISPORT_CAM", "")
    if env.strip().lstrip("-").isdigit():
        return [int(env)]
    import glob
    nums = sorted({int("".join(filter(str.isdigit, os.path.basename(p))) or -1)
                   for p in glob.glob("/dev/video*")})
    nums = [n for n in nums if n >= 0]
    return nums or [0]          # không có /dev/video* (vd macOS) → thử 0


def _open_camera(cv2, cam: int | None):
    """Mở webcam, trả (cap, index) hoặc (None, None).

    Trên NEO/Linux camera thật có thể KHÔNG ở index 0 (các node /dev/video phụ:
    `cedrus` = bộ giải mã video phần cứng, metadata…). Ta **ép backend V4L2** để mở nhanh
    và chỉ thử các /dev/video* có thật; node nào không đọc được khung thì bỏ qua.
    """
    backend = getattr(cv2, "CAP_V4L2", 0)
    for idx in _camera_candidates(cam):
        cap = cv2.VideoCapture(idx, backend) if backend else cv2.VideoCapture(idx)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                return cap, idx
        cap.release()
    return None, None


class MouseHands:
    name = "mouse"
    has_camera = False
    predarkened = False

    def read(self):
        mx, my = pygame.mouse.get_pos()
        return None, [(float(mx), float(my))]

    def close(self):
        pass


class _CameraBase:
    """Bắt webcam + nhận diện ở luồng riêng; read() lấy kết quả mới nhất, không chặn."""
    name = "camera"
    has_camera = True

    def __init__(self, cam: int | None = None, darken_bg: float = 0.0):
        import cv2
        self.cv2 = cv2
        self.cap, self.cam_index = _open_camera(cv2, cam)
        if self.cap is None:
            raise RuntimeError("Không mở được webcam (đã dò các /dev/video*)")
        # MJPG + 640×480 + buffer 1: USB nhẹ hơn, KHÔNG giữ frame cũ → giảm trễ/lác trên ARM.
        try:
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        except Exception:
            pass
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAP_W)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAP_H)
        try:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        self._darken = darken_bg
        self.predarkened = darken_bg > 0      # renderer bỏ lớp mờ RGBA khi nền đã tối sẵn
        self._lock = threading.Lock()
        self._frame_bytes = None
        self._pts_raw: list = []
        self._fid = 0
        self._last_fid = -1
        self._surf = None
        self._pts: list = []
        self._prev: list = []
        self._hold = 0
        self._stop = False
        self._latest_rgb = None          # frame mới nhất cho luồng nhận diện
        self._latest_rgb_id = 0
        self._cap_thread = None
        self._det_thread = None

    def _start(self):
        # 2 LUỒNG tách biệt: chụp (nhanh, đẩy hình mượt) + nhận diện (chậm, không khoá hình).
        self._cap_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._det_thread = threading.Thread(target=self._detect_loop, daemon=True)
        self._cap_thread.start()
        self._det_thread.start()

    # --- backend cài đặt 3 móc này ---
    def _build(self):
        """Dựng bộ nhận diện TRONG luồng nhận diện (MediaPipe Tasks chỉ an toàn 1 luồng)."""
        raise NotImplementedError

    def _detect(self, ctx, rgb, ts):
        """rgb = mảng RGB 640×480 đã soi gương → list[(x, y)] trong hệ C.W×C.H."""
        raise NotImplementedError

    def _release(self, ctx):
        pass

    def _capture_loop(self):
        """Chụp + đẩy hình webcam NGAY (không chờ nhận diện) → nền mượt ~tốc độ camera."""
        cv2 = self.cv2
        while not self._stop:
            ok, frame = self.cap.read()
            if not ok:
                continue
            frame = cv2.flip(frame, 1)       # soi gương
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            disp = cv2.resize(rgb, (C.W, C.H))
            if self._darken:
                disp = darken(disp, self._darken)
            with self._lock:
                self._frame_bytes = disp.tobytes()
                self._fid += 1
                self._latest_rgb = rgb        # giao cho luồng nhận diện (frame mới nhất, chưa làm tối)
                self._latest_rgb_id = self._fid

    def _detect_loop(self):
        """Nhận diện ở luồng riêng trên frame mới nhất; chậm cũng KHÔNG làm khựng hình."""
        pin_vision_thread()
        ctx = self._build()
        ts = 0
        last_id = -1
        while not self._stop:
            with self._lock:
                rgb = self._latest_rgb
                rid = self._latest_rgb_id
            if rgb is None or rid == last_id:
                time.sleep(0.005)            # chưa có frame mới → nhường CPU
                continue
            last_id = rid
            ts += int(1000 / C.FPS)
            try:
                pts = self._detect(ctx, rgb, ts)
            except Exception:
                pts = []
            with self._lock:
                self._pts_raw = pts
        self._release(ctx)

    def read(self):
        with self._lock:
            fid, b, raw = self._fid, self._frame_bytes, list(self._pts_raw)
        if b is None:
            return None, []
        if fid != self._last_fid:
            self._surf = pygame.image.frombuffer(b, (C.W, C.H), "RGB")
            self._last_fid = fid
            self._pts = self._smooth(raw)
        return self._surf, self._pts

    def _smooth(self, raw):
        """Làm mượt + giữ danh tính từng điểm qua các khung.

        Bản đầu gán danh tính bằng cách **sắp theo x**, nên hễ SỐ ĐIỂM đổi là EMA bị
        reset và con trỏ nhảy sang tay kia. Đo trên đoạn ghi thật (533 khung, người
        vẫy tay): **12,1% số lần cập nhật nhảy hơn 100px, lớn nhất 406,7px** trên khung
        900×600 — người chơi thấy rõ là "tay không bám được, nhảy khá nhiều".

        Nay **ghép mỗi điểm cũ với điểm mới GẦN NÓ NHẤT**, điểm mới thừa thì thêm vào
        cuối. Cùng đoạn ghi đó: nhảy p90 **121,6 → 32,7px**, quá 100px còn **1,0%**.
        Lần đầu tiên (chưa có điểm cũ) vẫn sắp theo x để P1 là người bên trái.
        """
        if not raw:
            if self._prev and self._hold > 0:
                self._hold -= 1
                return self._prev
            self._prev = []
            return []
        self._hold = HOLD_FRAMES
        if not self._prev:
            self._prev = sorted(raw, key=lambda p: p[0])
            return self._prev
        free = list(range(len(raw)))
        out = []
        for px, py in self._prev:
            if not free:
                break
            j = min(free, key=lambda k: (raw[k][0] - px) ** 2 + (raw[k][1] - py) ** 2)
            free.remove(j)
            out.append((EMA * raw[j][0] + (1 - EMA) * px, EMA * raw[j][1] + (1 - EMA) * py))
        out += [raw[k] for k in free]
        self._prev = out
        return out

    def close(self):
        self._stop = True
        for t in (self._cap_thread, self._det_thread):
            if t:
                t.join(timeout=1.0)
        try:
            self.cap.release()
        except Exception:
            pass


class OpenCvCamera(_CameraBase):
    """Backend opencv — 'hand' dùng bám chuyển động, 'pose' dùng trừ nền MOG2."""

    def __init__(self, kind: str = "hand", max_points: int = 2, cam: int | None = None,
                 darken_bg: float = 0.0):
        det = opencv_detector_for(kind, max_points)
        super().__init__(cam, darken_bg)
        self._det = det
        self.name = f"camera-{'motion' if kind == 'hand' else 'presence'}"
        self._start()

    def _build(self):
        return self._det

    def _detect(self, det, rgb, ts):
        return det(rgb)


class HandCamera(_CameraBase):
    """Backend mediapipe — 21 điểm bàn tay, lấy đầu ngón trỏ (landmark 8)."""

    def __init__(self, max_hands: int = 2, cam: int | None = None, darken_bg: float = 0.0):
        super().__init__(cam, darken_bg)
        self._n = max_hands
        if not os.path.exists(_HAND_MODEL):
            raise RuntimeError(f"Thiếu model {_HAND_MODEL}")
        self._start()

    def _build(self):
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        return vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=_HAND_MODEL),
                running_mode=vision.RunningMode.VIDEO, num_hands=self._n))

    def _detect(self, lm, rgb, ts):
        import mediapipe as mp
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = lm.detect_for_video(img, ts)
        return [(h[8].x * C.W, h[8].y * C.H) for h in res.hand_landmarks]

    def _release(self, lm):
        lm.close()


class PoseCamera(_CameraBase):
    """Backend mediapipe — landmarks Pose: 0 = mũi (đầu); 27/28 = cổ chân trái/phải."""

    def __init__(self, max_bodies: int = 2, cam: int | None = None, landmarks=(0,),
                 darken_bg: float = 0.0):
        super().__init__(cam, darken_bg)
        self._n = max_bodies
        self._lms = landmarks
        if not os.path.exists(_POSE_MODEL):
            raise RuntimeError(f"Thiếu model {_POSE_MODEL}")
        self._start()

    def _build(self):
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        return vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=_POSE_MODEL),
                running_mode=vision.RunningMode.VIDEO, num_poses=self._n))

    def _detect(self, lm, rgb, ts):
        import mediapipe as mp
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = lm.detect_for_video(img, ts)
        return [(pose[i].x * C.W, pose[i].y * C.H)
                for pose in res.pose_landmarks for i in self._lms]

    def _release(self, lm):
        lm.close()


def _open(backend, kind, count, darken_bg):
    if backend == "opencv":
        return OpenCvCamera(kind, max_points=count, darken_bg=darken_bg)
    if backend == "mediapipe":
        if kind == "hand":
            return HandCamera(max_hands=count, darken_bg=darken_bg)
        if kind == "foot":
            # chuỗi 2 chân để VẼ khung + bám bàn chân:
            # [hôngA, gốiA, cổ chânA, bàn chânA, hôngB, gốiB, cổ chânB, bàn chânB]
            return PoseCamera(max_bodies=1, landmarks=(23, 25, 27, 31, 24, 26, 28, 32),
                              darken_bg=darken_bg)
        return PoseCamera(max_bodies=count, darken_bg=darken_bg)
    raise RuntimeError(f"backend không rõ: {backend}")


def get_source(kind: str = "hand", prefer: str = "camera", count: int = 2, backend=None):
    """kind='hand' (tay) | 'pose' (đầu) | 'foot' (2 cổ chân). Fallback chuột nếu không có camera."""
    if prefer != "camera":
        return MouseHands()
    first = resolve_backend(backend)
    order = [first] + [b for b in ("opencv", "mediapipe") if b != first]
    darken_bg = C.BG_DARKEN if C.IS_ARM else 0.0
    for name in order:
        try:
            return _open(name, kind, count, darken_bg)
        except Exception as exc:
            print(f"[vision] {name}/{kind}: {exc}")
    print("[vision] → fallback chuột")
    return MouseHands()


def get_hand_source(prefer: str = "camera", max_hands: int = 2):   # tương thích cũ
    return get_source("hand", prefer, max_hands)
