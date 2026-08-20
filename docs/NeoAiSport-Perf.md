# NeoAiSport — Hiệu năng trên NEO One

> Đo thật trên máy NEO One, không ước lượng. Trả lời hai câu hỏi:
> **(1) vì sao game chậm và giật?** **(2) có nên đổi sang YOLO26-pose không?**
> Cập nhật: 2026-08-20.

## 1. Máy thật là gì

| Mục | Giá trị đo được |
|---|---|
| Board | `hechuang,x96-q` (LPDDR3) |
| CPU | **Cortex-A53 ×4 @ 1.512 GHz**, governor `performance` |
| Cờ CPU | `fp asimd aes pmull sha1 sha2 crc32` — **KHÔNG có `asimddp`** |
| GPU | Mali-G31 / Panfrost, GLES 3.1 (`direct rendering: Yes`) |
| RAM | 1970 MB |
| Hệ | Armbian bookworm, kernel 6.17 sunxi64, Python 3.11.2 |
| Sức mạnh fp32 | **4,6–6,5 GFLOPS** cả 4 core (sgemm 256²/512²) |

Hai hệ quả bám theo mọi quyết định phía dưới:

- **~5 GFLOPS là trần tính toán.** Mọi mạng nơ-ron phải nằm gọn trong ngân sách đó.
- **Thiếu `asimddp` ⇒ lượng tử hoá int8 gần như vô ích.** Đo thật: int8 chỉ nhanh hơn **11%**
  (bình thường trên Cortex-A55/A76 là 3–4×). Máy cũng **không có NPU**.

### Camera

Camera thật là **`/dev/video2`** ("rapoo camera"). `/dev/video0` là **`cedrus` — bộ giải mã
video phần cứng của Allwinner, KHÔNG phải camera**; index còn nhảy giữa các lần boot.
Phần cứng ghi MJPG 640×480 **@30 fps** nhưng thực tế chỉ lấy được **20,8 fps**; ép
`CAP_PROP_FPS=30` + khoá phơi sáng làm **tệ hơn** (14,7 fps) → thủ phạm là **phơi sáng tự động
trong phòng thiếu sáng**, không phải phần mềm. Tăng ánh sáng phòng là cách rẻ nhất.

## 2. Ngân sách một khung hình (trước tối ưu)

| Chặng | ms (median) |
|---|---:|
| `cap.read()` camera thật | 48–60 |
| `cv2.flip` | 2,9 |
| `cv2.cvtColor` BGR→RGB | 1,4 |
| `cv2.resize` → 900×600 | 7,5 |
| `tobytes()` (1,62 MB) | 1,8 |
| **MediaPipe HandLandmarker** | **312–410** |
| **MediaPipe PoseLandmarker lite** | **326** (650 khi có người trong khung) |
| `blit` nền 900×600 | 6,1 |
| `blit` lớp mờ RGBA toàn màn | 7,2 |
| `display.flip()` | 10,6 |
| **Tổng một khung vẽ** | **29–31 → trần 33 fps** |

Chạy thật Bắt Dế 18 giây: **vẽ 19,8 fps, khung camera tới game 13,4 fps.**

## 3. Bốn nguyên nhân gốc

**1. MediaPipe 312–410 ms mỗi lần nhận diện = 2,4–3,2 Hz.**
Điều quan trọng nhất, và trái với trực giác:

| Thử | Kết quả |
|---|---|
| đầu vào 640×480 | 312 ms |
| đầu vào 320×240 | **311 ms** — không đổi |
| `num_hands=2` | 312 ms |
| `num_hands=1` | **317 ms** — không đổi |

→ **Hạ độ phân giải đầu vào KHÔNG giúp gì**: MediaPipe tự resize nội bộ về 192²/224².
Chi phí nằm ở **detector chạy lại mỗi khung khi chưa bám được gì** — tức đúng lúc người chơi
đang vẫy tay mong được nhận. Ghi chú này bác bỏ một giả định trong `NeoAiSport-Plan.md` §5.

**2. XNNPACK chiếm cả 4 core → luồng vẽ đói CPU.** Đo được: `cv2.resize` 900×600 chậm từ
**4,7 ms lên 16,4 ms** khi chỉ còn 1 core. Đây chính là cái "giật".

**3. Vòng vẽ tự nó đã trần 33 fps** mà game xin `tick(60)` — một con số không có thật.

**4. Camera chỉ cho 20,8 fps**, tới tay game còn 13,4 fps (do tranh CPU).

## 4. Đánh giá YOLO26-pose — đo thật, không ước lượng

Export `yolo26n-pose` sang ONNX (opset 13, simplify), chạy **ONNX Runtime 1.29, 4 luồng,
trên chính NEO One**:

| Model | GFLOPs | ms | fps |
|---|---:|---:|---:|
| yolo26n-pose 640 fp32 | 7,6 | **2006** | 0,50 |
| yolo26n-pose 320 fp32 | 1,9 | 515 | 1,94 |
| yolo26n-pose 320 int8 | 1,9 | 457 | 2,19 |
| yolo26n-pose 192 fp32 | 0,7 | 205 | 4,88 |
| yolo26n-pose 192 int8 | 0,7 | 182 | 5,50 |
| *MediaPipe HandLandmarker (đang dùng)* | | *312* | *3,2* |
| *MediaPipe PoseLandmarker lite* | | *326* | *3,1* |

**Kết luận: chuyển sang YOLO26 sẽ CHẬM ĐI.**

- ở 640 (mức chất lượng Ultralytics công bố): **chậm hơn 6,4×**
- ở 320: **chậm hơn 1,6×**
- chỉ ở 192² mới nhanh hơn (182 vs 312 ms), nhưng 5,5 fps vẫn không chơi được và pose ở
  192 px thì rất yếu

**Lý do kiến trúc.** YOLO26 là **detector một pha quét toàn khung mỗi frame**; MediaPipe là
**pipeline hai pha có bám** (detector 192², landmark 224² chỉ trên ROI). Trên CPU ~5 GFLOPS
không có int8-dotprod, kiến trúc hai pha thắng tuyệt đối. Con số marketing "YOLO26 nhanh hơn
YOLO11 43% trên CPU" đo trên **Intel Xeon @ 2.0 GHz** — không suy ra được cho Cortex-A53.

**Ba lý do phụ ngoài tốc độ:**

1. **Giấy phép.** Ultralytics YOLO26 là **AGPL-3.0 / Enterprise**. NeoAiSport là repo
   **public MIT** → xung đột thật: hoặc AGPL hoá cả app, hoặc mua giấy phép Enterprise.
2. **Không có model bàn tay.** YOLO-pose là COCO-17 → chỉ có **cổ tay**, không có đầu ngón.
   Bắt Dế và Đỡ Bóng đang dùng landmark 8 (đầu ngón trỏ).
3. **Nặng.** `ultralytics` + `torch` trên ARM ≈ 1 GB. Đường ONNX-only nhẹ hơn nhưng vẫn là
   một ngăn xếp nữa phải nuôi.

> **Quyết: giữ MediaPipe, không chuyển sang YOLO.**

## 5. Hướng đã chọn — bộ nhận diện đúng tầm bài toán

Game của ta **chỉ cần một điểm 2D mỗi người**: tay đang ở đâu, đầu đang ở đâu. Dùng một
mạng 21 điểm / 33 khớp cho việc đó là trả giá gấp trăm lần cho thứ không dùng đến.

| Nhu cầu | Trước | Sau | Nhanh hơn |
|---|---:|---:|---:|
| Vị trí bàn tay (Bắt Dế, Đỡ Bóng) | HandLandmarker 312 ms | `MotionDetector` **4,1 ms** | **76×** |
| Vị trí đầu (Hứng Mưa) | PoseLandmarker 326–650 ms | `FaceDetector` **18,3 ms** | **18–35×** |

- `MotionDetector` — khác khung ảnh ở 320×240, ngưỡng + giãn nở, lấy 2 vùng chuyển động lớn
  nhất làm 2 bàn tay. Hợp tự nhiên với game "vẫy tay": thứ đang chuyển động **chính là** thứ
  cần bám.
- `FaceDetector` — Haar frontal face ở 320×240 (160×120 còn 8,9 ms nếu cần nhẹ hơn nữa).

**MediaPipe vẫn được giữ nguyên** làm backend "chính xác cao" cho Mac/PC. Lớp
`input/vision.py` đã trừu tượng hoá sẵn nên hai backend dùng chung một giao diện.

## 6. Những gì đã thay đổi trong mã

| # | Thay đổi | Nơi | Lãi đo được |
|---|---|---|---|
| 1 | Backend `opencv`: `MotionDetector` + `FaceDetector` | `input/vision.py` | 18–76× khâu nhận diện |
| 2 | Chọn backend tự động (`auto` → opencv trên ARM) | `vision.resolve_backend` | — |
| 3 | Ghim luồng thị giác vào nửa core trên | `vision.pin_vision_thread` | luồng vẽ hết đói CPU |
| 4 | Nhịp vẽ 30 fps trên ARM | `config.fps_target` | giảm nửa tải vẽ |
| 5 | Làm tối nền bằng `cv2` thay lớp mờ RGBA toàn màn | `vision.darken` + 3 renderer | **7,2 → ~1 ms** |
| 6 | Cửa sổ `SCALED\|DOUBLEBUF` trên ARM | `ui/screen.py` | **30,8 → 24,5 ms** |

Điểm 5 hoạt động vì nền camera vốn đã đi qua `cv2`: làm tối ngay trên mảng ảnh rẻ hơn nhiều
so với alpha-blend 540.000 điểm ảnh bằng phần mềm trong SDL.

### Kết quả — A/B bằng chính mã đã ship, Bắt Dế 18 giây trên NEO One

| | Vẽ | Khung camera | Cập nhật vị trí |
|---|---:|---:|---:|
| Gốc (trước loạt thay đổi này) | 19,8 fps | 13,4 fps | 2,4–3,2 Hz |
| `backend=mediapipe` (đã có #3–#6) | 21,3 fps | 12,7 fps | 2,4–3,2 Hz |
| **`backend=opencv` (mặc định trên ARM)** | **27,1 fps** | 14,7 fps | **14,3 Hz** |

**Vẽ 19,8 → 27,1 fps (1,37×)** và **tần suất điều khiển tăng ~5×**, không thêm phụ thuộc nào.
27,1/30 = 90% nhịp mục tiêu.

## 7. Cách điều khiển

| Biến môi trường | Ý nghĩa |
|---|---|
| `NEOAISPORT_VISION` | `auto` (mặc định) · `mediapipe` · `opencv` |
| `NEOAISPORT_VISION_CORES` | vd `2,3` — ghim luồng thị giác; bỏ trống = nửa core trên |
| `NEOAISPORT_FPS` | ghi đè nhịp vẽ (mặc định 30 trên ARM, 60 nơi khác) |
| `NEOAISPORT_CAM` | ép index camera (trên NEO One này là `2`) |

```bash
# so sánh hai backend trên NEO
NEOAISPORT_VISION=mediapipe make run-batde
NEOAISPORT_VISION=opencv    make run-batde
```

## 8. Việc còn lại

- Nghiệm thu có người chơi thật đứng trước camera (số liệu §6 đo trong phòng không có người,
  nên nhánh mediapipe rơi vào đúng trường hợp xấu nhất "không bao giờ bám được", còn nhánh
  opencv có lẫn nhiễu chuyển động).
- `_camera_candidates` nên lọc theo V4L2 capture caps thay vì thử tuần tự qua `cedrus`.
- Cân nhắc dựng `MotionDetector` thành bám có trạng thái (Kalman/CSRT) nếu nhiễu nền gây khó.
- Ánh sáng phòng: đủ sáng thì camera lên 30 fps.

---

_Tài liệu liên quan: [`NeoAiSport-Plan.md`](NeoAiSport-Plan.md) · [`NEO-ONE-INSTALL.md`](NEO-ONE-INSTALL.md)_
