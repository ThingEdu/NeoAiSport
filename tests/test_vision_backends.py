"""Test backend thị giác OpenCV (không cần camera, không cần MediaPipe)."""
import numpy as np
import pytest

import neoaisport.config as C
from neoaisport.input import vision


def _blank(w=640, h=480, level=90):
    return np.full((h, w, 3), level, dtype=np.uint8)


def _with_square(cx, cy, size=70, **kw):
    img = _blank(**kw)
    img[cy - size // 2:cy + size // 2, cx - size // 2:cx + size // 2] = 255
    return img


# ---- bám chuyển động (thay HandLandmarker) ----

def test_motion_detector_reports_where_the_blob_appeared():
    det = vision.MotionDetector(max_points=2)
    det(_blank())                                   # khung nền
    pts = det(_with_square(160, 120))               # vật xuất hiện ở 1/4 trên-trái
    assert len(pts) == 1
    x, y = pts[0]
    assert x == pytest.approx(C.W * 0.25, abs=C.W * 0.08)
    assert y == pytest.approx(C.H * 0.25, abs=C.H * 0.08)


def test_motion_detector_reports_nothing_when_frame_is_unchanged():
    det = vision.MotionDetector(max_points=2)
    frame = _with_square(320, 240)
    det(frame)
    assert det(frame) == []


def test_motion_detector_keeps_only_the_largest_blobs():
    det = vision.MotionDetector(max_points=2)
    det(_blank())
    img = _blank()
    for cx in (100, 320, 540):
        img[200:270, cx - 35:cx + 35] = 255
    assert len(det(img)) == 2


# ---- hình học dùng chung ----

def test_boxes_become_centres_scaled_to_the_game_frame():
    pts = vision.boxes_to_points([(0, 0, 80, 60)], 320, 240, 1)
    assert pts == [(C.W * 0.125, C.H * 0.125)]


def test_boxes_are_ranked_by_area_before_trimming():
    boxes = [(0, 0, 10, 10), (100, 100, 80, 80), (200, 0, 40, 40)]
    pts = vision.boxes_to_points(boxes, 320, 240, 1)
    assert pts == [(140 / 320 * C.W, 140 / 240 * C.H)]


# ---- bám khuôn mặt (thay PoseLandmarker cho Hứng Mưa) ----

def test_face_detector_reports_nothing_on_a_flat_image():
    det = vision.FaceDetector(max_points=2)
    assert det(_blank()) == []


# ---- ghim CPU cho luồng thị giác ----

def test_vision_cores_reserves_the_upper_half_on_a_quad_core():
    assert vision.vision_cores(4) == {2, 3}


def test_vision_cores_declines_to_pin_when_there_are_too_few_cores():
    assert vision.vision_cores(2) is None


def test_vision_cores_honours_an_explicit_override():
    assert vision.vision_cores(8, override="0,1") == {0, 1}


# ---- chọn backend ----

def test_auto_backend_is_opencv_on_arm():
    assert vision.resolve_backend("auto", is_arm=True) == "opencv"


def test_auto_backend_is_mediapipe_off_arm():
    assert vision.resolve_backend("auto", is_arm=False) == "mediapipe"


def test_explicit_backend_wins_over_arm_detection():
    assert vision.resolve_backend("mediapipe", is_arm=True) == "mediapipe"


# ---- làm tối nền bằng cv2 (thay lớp mờ RGBA toàn màn) ----

def test_darkening_lowers_brightness_and_keeps_the_buffer_shape():
    src = _blank(level=200)
    out = vision.darken(src, 0.62, 8)
    assert out.shape == src.shape and out.dtype == src.dtype
    assert int(out[0, 0, 0]) < 200


# ---- API gói ----

def test_opencv_backends_are_exported_from_the_input_package():
    from neoaisport.input import FaceCamera, MotionCamera

    assert issubclass(MotionCamera, vision._CameraBase)
    assert issubclass(FaceCamera, vision._CameraBase)
