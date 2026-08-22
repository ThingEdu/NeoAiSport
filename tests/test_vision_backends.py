"""Test backend thị giác OpenCV (không cần camera, không cần MediaPipe)."""
import numpy as np
import pytest

import neoaisport.config as C
from neoaisport.input import vision


def _blank(w=640, h=480, level=90):
    return np.full((h, w, 3), level, dtype=np.uint8)


def _with_square(cx, cy, size=110, **kw):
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
        img[180:290, cx - 55:cx + 55] = 255
    assert len(det(img)) == 2


# ---- hình học dùng chung ----

def test_boxes_become_centres_scaled_to_the_game_frame():
    pts = vision.boxes_to_points([(0, 0, 80, 60)], 320, 240, 1)
    assert pts == [(C.W * 0.125, C.H * 0.125)]


def test_boxes_are_ranked_by_area_before_trimming():
    boxes = [(0, 0, 10, 10), (100, 100, 80, 80), (200, 0, 40, 40)]
    pts = vision.boxes_to_points(boxes, 320, 240, 1)
    assert pts == [(140 / 320 * C.W, 140 / 240 * C.H)]


# ---- không có ai trong khung ----

def test_presence_detector_reports_nothing_when_nobody_is_there():
    det = vision.PresenceDetector(max_points=2)
    for _ in range(40):
        pts = det(_blank(w=320, h=240))
    assert pts == []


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

def test_opencv_backend_is_exported_from_the_input_package():
    from neoaisport.input import OpenCvCamera

    assert issubclass(OpenCvCamera, vision._CameraBase)


# ---- giữ dấu khi tay dừng lại (Đỡ Bóng: giơ tay giữ bóng, tay gần như đứng yên) ----

def test_motion_detector_keeps_reporting_a_hand_that_stopped_moving():
    det = vision.MotionDetector(max_points=2)
    det(_blank())
    moved = _with_square(160, 120)
    det(moved)
    for _ in range(6):                       # khung y hệt = không còn chuyển động
        pts = det(moved)
    assert len(pts) == 1
    assert pts[0][0] == pytest.approx(C.W * 0.25, abs=C.W * 0.10)


def test_motion_detector_forgets_the_hand_once_the_trail_goes_cold():
    det = vision.MotionDetector(max_points=2)
    det(_blank())
    moved = _with_square(160, 120)
    det(moved)
    for _ in range(120):
        pts = det(moved)
    assert pts == []


# ---- nhận diện SỰ HIỆN DIỆN cho Hứng Mưa (thay Haar, vốn chết khi nghiêng người) ----

def _person(cx=160, tilt=0):
    """Người tổng hợp trên nền xám: thân ellipse + đầu."""
    img = np.full((240, 320, 3), 120, dtype=np.uint8)
    body = np.zeros((240, 320), np.uint8)
    import cv2
    cv2.ellipse(body, (cx, 150), (46, 80), tilt, 0, 360, 200, -1)
    cv2.circle(body, (cx + int(60 * np.sin(np.radians(tilt))), 60), 26, 210, -1)
    img[body > 0] = 200
    return img


def _learned(det, frames=40):
    for _ in range(frames):
        det(np.full((240, 320, 3), 120, dtype=np.uint8))
    return det


def test_presence_detector_finds_a_subject_that_is_standing_still():
    det = _learned(vision.PresenceDetector(max_points=1))
    person = _person()
    for _ in range(60):                      # đứng yên suốt 60 khung
        pts = det(person)
    assert len(pts) == 1


def test_presence_detector_reports_the_head_not_the_centre_of_mass():
    det = _learned(vision.PresenceDetector(max_points=1))
    person = _person()
    det(person)
    (x, y), = det(person)
    assert x == pytest.approx(C.W / 2, abs=C.W * 0.12)
    assert y < C.H * 0.40                    # đầu ở phần trên, không phải trọng tâm thân


def test_presence_detector_still_finds_a_leaning_subject():
    det = _learned(vision.PresenceDetector(max_points=1))
    for tilt in (10, 25, 40):
        assert len(det(_person(tilt=tilt))) == 1, f"mất dấu ở {tilt}°"


# ---- ánh xạ kind → bộ nhận diện opencv ----

def test_hand_games_use_motion_detection():
    assert isinstance(vision.opencv_detector_for("hand", 2), vision.MotionDetector)


def test_head_games_use_presence_detection():
    assert isinstance(vision.opencv_detector_for("pose", 2), vision.PresenceDetector)


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        vision.opencv_detector_for("foot", 2)


def test_presence_detector_stays_quiet_while_the_background_settles():
    """Khung ĐẦU TIÊN của MOG2 coi cả cảnh là tiền cảnh → báo bừa một 'người'.
    Đo trên NEO: đúng 1/60 khung, và cơ chế giữ 8 khung kéo dài nó ~0,5s ngay
    đầu lượt chơi, đủ để rổ Hứng Mưa nhảy sang chỗ sai và bắt nhầm giọt."""
    det = vision.PresenceDetector(max_points=1)
    assert det(_person()) == []


def test_presence_detector_works_again_after_the_warm_up():
    det = vision.PresenceDetector(max_points=1)
    blank = np.full((240, 320, 3), 120, dtype=np.uint8)
    for _ in range(vision.PRESENCE_WARMUP + 30):
        det(blank)
    assert len(det(_person())) == 1


def test_presence_detector_tracks_a_player_who_was_there_from_the_start():
    """Người chơi LUÔN đã ở trong khung trước khi lượt bắt đầu — đó là ca thật, chứ
    không phải ca "nền trống rồi người bước vào".

    Giới hạn nền tảng của MOG2: đối tượng có mặt lúc mô hình nền được khởi tạo thì
    CHÍNH LÀ nền — đứng im tuyệt đối là vô hình, không learning_rate nào cứu được.
    Nhưng Hứng Mưa bắt người chơi NGHIÊNG người, nên luôn có cử động lớn; việc cần
    làm là học nền đủ CHẬM để họ không bị nuốt lại giữa hai lần nghiêng.

    Đo trên NEO One với người thật (22s): lr=0,001 → bám 75%, mất dấu dài nhất
    **4,63s**; lr=0,0001 → bám 100%, không mất lần nào.
    """
    det = vision.PresenceDetector(max_points=1)
    hits = worst = gap = 0
    frames = 45 * 15                              # một lượt chơi 45s ở ~15fps
    for i in range(frames):
        cx = 160 + int(70 * np.sin(i / 9.0))      # nghiêng qua lại như khi chơi thật
        pts = det(_person(cx=cx))
        if i < 20:
            continue
        if pts:
            hits += 1
            gap = 0
        else:
            gap += 1
            worst = max(worst, gap)
    coverage = hits / (frames - 20)
    assert coverage > 0.85, f"chỉ bám được {100*coverage:.0f}%"
    assert worst <= vision.HOLD_FRAMES, f"mất dấu {worst} khung, dài hơn mức giữ được"


# ---- chống NHẢY (phản hồi khi chơi thật: "tay không bám được, nhảy khá nhiều") ----

class _Src(vision._CameraBase):
    """Vỏ mỏng để test riêng phép làm mượt, không cần camera."""

    def __init__(self):
        self._prev = []
        self._hold = 0


def test_a_second_hand_appearing_does_not_teleport_the_first():
    """Bug thật: gán danh tính bằng cách sắp theo x, nên khi SỐ ĐIỂM đổi thì EMA bị
    reset và điểm 0 nhảy sang tay kia. Đo trên đoạn ghi thật: 12,1% số lần cập nhật
    nhảy hơn 100px, lớn nhất 406,7px trên khung 900×600."""
    s = _Src()
    s._smooth([(700.0, 400.0)])                    # một tay bên phải
    out = s._smooth([(100.0, 100.0), (710.0, 410.0)])   # tay thứ hai xuất hiện bên trái
    assert abs(out[0][0] - 700) < 40, f"điểm 0 nhảy sang {out[0]}"


def test_points_keep_their_identity_across_frames():
    s = _Src()
    s._smooth([(100.0, 100.0), (800.0, 100.0)])
    out = s._smooth([(810.0, 100.0), (110.0, 100.0)])   # trả về theo thứ tự khác
    assert abs(out[0][0] - 100) < 40 and abs(out[1][0] - 800) < 40


def test_smoothing_is_gentle_enough_to_damp_jitter():
    s = _Src()
    s._smooth([(100.0, 100.0)])
    out = s._smooth([(200.0, 100.0)])
    moved = out[0][0] - 100
    assert moved < 35, f"EMA quá nhanh: nhích {moved:.0f}px cho bước nhảy 100px"


def test_hold_bridges_a_dropout_of_about_a_second():
    s = _Src()
    s._smooth([(400.0, 300.0)])
    for _ in range(vision.HOLD_FRAMES):
        assert s._smooth([]) == [(400.0, 300.0)]
    assert s._smooth([]) == []


def test_motion_detector_ignores_specks_too_small_to_be_a_hand():
    det = vision.MotionDetector(max_points=2)
    det(_blank())
    assert det(_with_square(160, 120, size=40)) == []      # đốm nhiễu
    det2 = vision.MotionDetector(max_points=2)
    det2(_blank())
    assert len(det2(_with_square(160, 120, size=140))) == 1   # bàn tay


def test_presence_detector_refuses_a_frame_where_everything_changed():
    """Camera bị xê dịch / đèn bật tắt → CẢ KHUNG thành tiền cảnh → vùng phủ kín →
    điểm rơi đúng GIỮA khung và rổ Hứng Mưa đứng chết ở đó. Đo thật trên NEO: điểm x
    đứng nguyên 450,0 (= C.W/2) suốt 445 lần nhận diện. Thà không trả gì còn hơn."""
    det = vision.PresenceDetector(max_points=1)
    dark = np.full((240, 320, 3), 40, dtype=np.uint8)
    for _ in range(vision.PRESENCE_WARMUP + 20):
        det(dark)
    bright = np.full((240, 320, 3), 230, dtype=np.uint8)   # cảnh đổi hoàn toàn
    assert det(bright) == []


def test_presence_detector_recovers_after_the_scene_settles():
    det = vision.PresenceDetector(max_points=1)
    dark = np.full((240, 320, 3), 40, dtype=np.uint8)
    for _ in range(vision.PRESENCE_WARMUP + 20):
        det(dark)
    bright = np.full((240, 320, 3), 230, dtype=np.uint8)
    for _ in range(vision.PRESENCE_WARMUP + 20):          # học lại nền mới
        det(bright)
    person = _person()
    person[person[:, :, 0] == 120] = 230                   # nền sáng như cảnh mới
    assert len(det(person)) == 1
