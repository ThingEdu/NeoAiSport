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
**4,7 ms lên 16,4 ms** khi chỉ còn 1 core.

> ⚠️ **Đính chính (2026-08-30)**: từ số đo trên tôi đã kết luận "đây chính là cái giật" và
> thêm việc ghim core. Đo lại END-TO-END trên vòng lặp game thật thì **ghim core gần như
> không đem lại gì** — xem §6e. Số 4,7→16,4 ms là thật, nhưng nó đo một thao tác đơn lẻ khi
> bị bóp còn 1 core, không phải hành vi của cả vòng lặp.

**3. Vòng vẽ tự nó đã trần 33 fps** mà game xin `tick(60)` — một con số không có thật.

**4. Camera chỉ cho 20,8 fps**, tới tay game còn 13,4 fps (do tranh CPU).

## 4. Chọn bộ nhận diện — toàn bộ số đo trên NEO One

ONNX Runtime 1.29, 4 luồng, trên chính máy. Lượng tử hoá **tĩnh (QDQ, per-channel)**.

> Bảng dưới là bản rút gọn để ra quyết định. **Bảng đầy đủ 16 cấu hình** (fp32↔int8, 4 luồng
> vs 2 luồng ghim core, kích thước, thời gian nạp, độ chính xác int8) đo cùng một phiên và
> script chạy lại: [`BENCHMARK-NEO-ONE.md`](BENCHMARK-NEO-ONE.md).

| Bộ nhận diện | Việc | ms | fps | Giấy phép |
|---|---|---:|---:|---|
| OpenCV khác-khung 320×240 | 1 điểm 2D | **0,6–4,1** | 240+ | BSD |
| `cv2.aruco` detectMarkers 640×480 | thẻ có mã | 13,5 | 74 | BSD |
| OpenCV Haar face 320×240 | vị trí đầu | 18,3 | 55 | BSD |
| OpenCV MOG2 320×240 | thân người | 26,4 | 38 | BSD |
| YOLO26n pose 192 int8 | 17 khớp | 64,8 | 15,4 | **AGPL-3.0** |
| **NanoDet-Plus-m 320 int8** | detect 80 lớp | **100,6** | 9,9 | **Apache-2.0** |
| YOLO26n detect 320 int8 | detect 80 lớp | 126,0 | 7,9 | **AGPL-3.0** |
| YOLO26n pose 320 int8 | 17 khớp | 149,3 | 6,7 | **AGPL-3.0** |
| YOLO26n pose 320 fp32 | 17 khớp | 340,7 | 2,9 | AGPL-3.0 |
| MediaPipe HandLandmarker | 21 điểm bàn tay | 312 | 3,2 | Apache-2.0 |
| MediaPipe PoseLandmarker lite | 33 khớp | 326 | 3,1 | Apache-2.0 |

### Đo trên NGƯỜI THẬT (2026-08-22)

Bảng trên đo chi phí. Bảng này đo **có thấy người hay không** — người ngồi sẵn trong khung,
45 khung liên tiếp trên camera NEO One:

| Bộ nhận diện | Thấy người | Chi phí |
|---|---:|---:|
| MOG2 `PresenceDetector` | 37/37 sau warm-up | 24,4 ms |
| **Haar frontal-face** | **1/45 = 2,2%** | 46,9 ms |
| **NanoDet-Plus-m 320 int8, lớp `person`** | **45/45 = 100%** | 153,7 ms |

Haar 2,2% xác nhận việc bỏ nó là đúng (§6b). NanoDet là **đường duy nhất đã đo được** cho bám
người tuyệt đối tin cậy, kể cả khi họ đứng im — với giá gấp 6 lần MOG2.

### ⚠️ Đính chính bản đầu của tài liệu này

Bản đầu ghi "YOLO26 chậm hơn MediaPipe 1,6–6,4×". **Sai** — vì dùng *dynamic quantization*,
vốn không tăng tốc mạng tích chập (đo được: 316 ms, chỉ nhanh hơn fp32 7%). Làm đúng bằng
*static QDQ* thì YOLO26n-pose 320 int8 = **138 ms, tức NHANH HƠN MediaPipe 2,3×**.
Con số fp32 320 = 515 ms ghi lần đầu cũng là nhiễu; đo lại nhiều lần đều 338–341 ms.

### ⚠️ Bẫy: lượng tử hoá YOLO26 làm nó chết im lặng

Lượng tử hoá tĩnh **toàn đồ thị** khiến YOLO26 trả về conf tối đa **0.000** — không phát hiện
gì, nhưng vẫn chạy đủ tốc độ. Nguyên nhân: đầu giải mã end-to-end NMS-free
(`TopK` / `GatherElements` / `Mod`) không chịu được int8. Phải `nodes_to_exclude` ~10% node
cuối; khi đó conf 0.886/0.858 ≈ fp32 0.814/0.855.

**NanoDet không có vấn đề này** — đầu ra chỉ là tensor thô `(1, 2125, 112)`, lượng tử hoá
toàn đồ thị chạy ngay (lệch điểm trung bình 0,004–0,006).

### Vì sao KHÔNG chọn YOLO26

Không phải vì tốc độ — mà vì **giấy phép**. Trang license của Ultralytics nói rõ AGPL-3.0 phủ
cả mã huấn luyện **lẫn model sinh ra từ nó**; xuất ONNX không phải lối thoát; dùng thương mại
hoặc độc quyền phải mua Enterprise. NeoAiSport là repo **public MIT** → xung đột trực tiếp, và
máy NEO One bán ra là phân phối thương mại. Thêm nữa YOLO-pose là COCO-17, **chỉ có cổ tay,
không có đầu ngón** — Bắt Dế và Đỡ Bóng đang dùng landmark 8.

Ở việc detect thì **NanoDet vừa nhanh hơn (100,6 vs 126,0 ms) vừa là Apache-2.0** — nên lý do
kỹ thuật để chấp nhận AGPL không còn.

## 5. Hướng đã chọn — bộ nhận diện đúng tầm bài toán

Game của ta **chỉ cần một điểm 2D mỗi người**: tay đang ở đâu, đầu đang ở đâu. Dùng một
mạng 21 điểm / 33 khớp cho việc đó là trả giá gấp trăm lần cho thứ không dùng đến.

| Nhu cầu | Trước | Sau | Nhanh hơn |
|---|---:|---:|---:|
| Vị trí bàn tay (Bắt Dế, Đỡ Bóng) | HandLandmarker 312 ms | `MotionDetector` **6,8 ms** | **46×** |
| Vị trí đầu (Hứng Mưa) | PoseLandmarker 326–650 ms | `PresenceDetector` **18,5 ms** | **17–35×** |

_(chi phí đo trên camera thật của NEO One; số 4,1 / 26,4 ms trước đó đo trên khung tổng hợp)_

- `MotionDetector` — khác khung ảnh ở 320×240, ngưỡng + giãn nở, lấy 2 vùng chuyển động lớn
  nhất làm 2 bàn tay. Hợp tự nhiên với game "vẫy tay": thứ đang chuyển động **chính là** thứ
  cần bám. Kèm **vết nhiệt nguội dần** để không mất dấu tay dừng lại (§6b).
- `PresenceDetector` — trừ nền MOG2 ở 320×240, lấy **giữa-trên** của vùng lớn nhất làm điểm
  đầu (khớp với landmark mũi mà `PoseCamera` vẫn trả về). Bám được người **nghiêng tới 40°**,
  chỗ Haar frontal-face hỏng hẳn (§6b). ⚠️ Có hai giới hạn nền tảng phải biết — xem §6d.

**MediaPipe vẫn được giữ nguyên** làm backend "chính xác cao" cho Mac/PC. Lớp
`input/vision.py` đã trừu tượng hoá sẵn nên hai backend dùng chung một giao diện.

## 6. Những gì đã thay đổi trong mã

| # | Thay đổi | Nơi | Lãi đo được |
|---|---|---|---|
| 1 | Backend `opencv`: `MotionDetector` + `PresenceDetector` | `input/vision.py` | 17–46× khâu nhận diện |
| 2 | Chọn backend tự động (`auto` → opencv trên ARM) | `vision.resolve_backend` | — |
| 3 | Ghim luồng thị giác vào nửa core trên | `vision.pin_vision_thread` | luồng vẽ hết đói CPU |
| 4 | Nhịp vẽ 30 fps trên ARM | `config.fps_target` | giảm nửa tải vẽ |
| 5 | Làm tối nền bằng `cv2` thay lớp mờ RGBA toàn màn | `vision.darken` + 3 renderer | **7,2 → ~1 ms** |
| 6 | Cửa sổ `SCALED\|DOUBLEBUF` trên ARM | `ui/screen.py` | **30,8 → 24,5 ms** |

| 7 | `PresenceDetector` thay Haar cho Hứng Mưa | `input/vision.py` | Haar chết từ ±5–10° nghiêng |
| 8 | Vết nhiệt cho `MotionDetector` | `input/vision.py` | giữ tay dừng lại ~1,2s |
| 9 | `PRESENCE_WARMUP=8` | `input/vision.py` | hết bóng ma khung đầu (1/60 → 0/60) |
| 10 | `learning_rate` 0,001 → **0,0001** | `input/vision.py` | bám 75% → **100%**, hết mất dấu 4,63s |
| 11 | Ghép danh tính điểm theo khoảng cách | `input/vision.py` | nhảy p90 121,6 → **32,1px** |
| 12 | **Cache hình con Dế** | `ui/sprites.py` | `draw` 22,4 → **10,8ms** |
| 13 | Trần vẽ ARM 30 → **35 fps** | `config.py` | trễ mỗi khung 33,3 → **28,8ms** |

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

## 6b. ⚠️ Độ bền, không chỉ tốc độ — hai lỗi tìm ra khi kiểm lại

Loạt đo ban đầu chỉ đo **tốc độ**. Kiểm lại độ bền thì lộ ra hai vấn đề thật trong chính
các thay đổi ở §6.

### Haar face sụp khi người chơi nghiêng — mà Hứng Mưa chính là game nghiêng người

Xoay ảnh có mặt rõ (zidane.jpg, 640×480) rồi đếm số phát hiện:

| Nghiêng | Haar face | NanoDet person |
|---:|---:|---:|
| 0° | 1 | 4 |
| ±5° | 1 / **0** | 4 / 2 |
| ±10° | **0** | 2 / 3 |
| ±20° | **0** | 2 |
| ±40° | **0** | 1 |

Haar frontal-face **chết từ ±5–10°**. Toàn bộ cơ chế của Hứng Mưa là nghiêng người để hứng
giọt, nên `FaceDetector` gần như không dùng được cho game đó dù nó chỉ tốn 18,3 ms.

### Khác-khung mất dấu vật ĐỨNG YÊN sau ~0,1 giây

Đối tượng xuất hiện ở khung 10 rồi đứng yên, đếm số khung còn bám được trong 208 khung tiếp:

| Cách | Bám được | Mất dấu sau |
|---|---:|---|
| khác-khung (đang dùng) | **0 / 208** | ~0,1 s |
| MOG2 learningRate mặc định | 0 / 208 | ~0,1 s |
| MOG2 learningRate = 0,001 | 108 / 208 | ~7,3 s |
| **MOG2 learningRate = 0 (khoá nền)** | **208 / 208** | giữ tới cuối |

Bằng chứng sống: cùng đoạn A/B, phòng có chuyển động cho **14,27 Hz**, phòng đứng yên chỉ còn
**0,93 Hz**. Bắt Dế không sao (vẫy tay = chuyển động), nhưng **Đỡ Bóng** (giơ tay giữ bóng,
tay gần như đứng yên) sẽ mất dấu.

### MOG2 khoá nền giải quyết cả hai — với giá 26,4 ms

| Nghiêng | 0° | 10° | 20° | 30° | 40° |
|---|---|---|---|---|---|
| MOG2 vùng lớn nhất (px) | 13 210 | 13 220 | 13 308 | 13 432 | 13 566 |

Bám được ở mọi góc, và giữ được vật đứng yên. Đắt hơn khác-khung 43× (26,4 vs 0,61 ms) nhưng
vẫn **rẻ hơn NanoDet 3,8× và rẻ hơn MediaPipe 12×**.

Đánh đổi: `learningRate=0` cần một thời điểm **học nền**. Chỗ tự nhiên là trạng thái MENU
(học nền bình thường) rồi khoá khi vào lượt chơi. Hoặc dùng `learningRate=0,001` — giữ được
~7,3 s, đủ cho Hứng Mưa vì người chơi nghiêng liên tục nên nền luôn được làm mới.

> Lưu ý trung thực: hai thí nghiệm trên dùng **hình tổng hợp**, không phải người thật. Hướng
> kết luận vững vì cơ chế hỏng mang tính cấu trúc (Haar không bất biến với xoay; khác-khung
> theo định nghĩa cần chuyển động), nhưng con số chính xác cần nghiệm thu với người thật.

### ✅ Đã sửa

- `FaceDetector` (Haar) **đã bị bỏ hẳn**, thay bằng `PresenceDetector` (MOG2) cho `kind="pose"`.
  Điểm trả về là **giữa-trên** của vùng người, khớp với landmark mũi mà `PoseCamera` vẫn dùng,
  nên `huongmua` không phải sửa gì.
- `MotionDetector` **giữ thêm vết nhiệt nguội dần**: chuyển động nạp tức thì, và chỉ dùng tới
  vết nhiệt khi khung hiện tại đứng im — nên không trễ lúc tay đang di chuyển, mà tay dừng lại
  vẫn giữ được ~1,2 s (ở ~15 fps).
- **Cố tình KHÔNG khoá nền hẳn** (`learningRate=0`). Khoá nền giữ người đứng yên vô hạn, nhưng
  nếu học nền lúc người chơi đã đứng trong khung thì họ bị nuốt vào nền và **biến mất hẳn** —
  hỏng nặng hơn. `learningRate=0,001` giữ ~7,3 s rồi nhoà dần, và hồi lại ngay khi người chơi
  cử động: xuống cấp êm thay vì hỏng đứt.
- Đo lại trên camera thật NEO One: `camera-motion` **6,8 ms**, `camera-presence` **18,5 ms**,
  và cả hai **không báo bừa** khi phòng trống (0% và 5% thời gian có điểm).

### Hai phát hiện vận hành khác

- **Index camera nhảy**: `/dev/video2` → `/dev/video1` sau khi cắm lại USB. Tự dò trong
  `_camera_candidates` xử lý đúng, nhưng vẫn dò qua `cedrus` (video0, bộ giải mã phần cứng)
  trước — nên lọc theo V4L2 capture caps.
- **OpenCV 5.0 bỏ `cv2.data.haarcascades`** (đã kiểm chứng: cv2 5.0.0 không còn file cascade;
  4.14 vẫn có). `FaceDetector` sẽ hỏng khi nâng OpenCV — thêm một lý do nữa để bỏ Haar.

## 6c. NeoAiSport có cần NanoDet không?

**Không cần để thay thế.** NanoDet là **detect-only, không có keypoint**, nên:

| Game | Cần gì | Cách đúng | NanoDet giúp được? |
|---|---|---|---|
| Bắt Dế | 1 điểm bàn tay đang vẫy | khác-khung 4,1 ms | ✗ COCO không có lớp "bàn tay" |
| Đỡ Bóng | 1 điểm bàn tay gần đứng yên | **MOG2 khoá nền** 26,4 ms | ✗ như trên |
| Hứng Mưa | vị trí ngang của người | **MOG2 khoá nền** 26,4 ms | △ bền hơn nhưng đắt gấp 3,8× |

**Chỗ NanoDet thật sự đáng dùng là GAME MỚI**, không phải thay thế: mang vật thật tới camera
(săn tìm đồ vật, phân loại rác nối với bottle-sorter, đếm đồ). COCO có sẵn bottle, cup, book,
teddy bear, sports ball, banana, apple, scissors, cell phone… nên **không cần huấn luyện gì**.
100,6 ms / 9,9 fps là quá đủ cho game vật thể.

**Cập nhật 2026-08-22** — có một chỗ nữa NanoDet là lựa chọn hợp lý, mà bản đầu tài liệu này
chưa thấy: bám người **không phụ thuộc cử động**. Đo trên người ngồi sẵn: NanoDet `person`
**100%** so với MOG2 (phụ thuộc biên độ nghiêng, 74–93%) và Haar (2,2%). Hiện Hứng Mưa vẫn
dùng MOG2 vì rẻ hơn 6 lần và game vốn bắt người chơi nghiêng — nhưng nếu thêm game cần người
đứng yên thì NanoDet là đường đã đo được.

## 6d. Nghiệm thu với NGƯỜI THẬT — và hai lỗi chỉ lộ ra ở đó

Ba game đều chạy trọn vòng trên NEO One (menu → vào lượt → kết quả), chữ Việt có dấu hiển thị
chuẩn. Nhưng **ba lỗi nặng nhất của đợt này không test nào bắt được** — chúng chỉ lộ ra khi
chạy thật với người thật.

### Số đo trên camera thật

| Nguồn | Có điểm bám | Nhịp cập nhật | Nhận diện |
|---|---:|---:|---:|
| `camera-motion` (Bắt Dế, Đỡ Bóng) | 75,4% thời gian | 9,80 Hz | 7,1 ms |
| `camera-presence` (Hứng Mưa) | **94,6%** thời gian | — | 24,0 ms |

### Lỗi 1 — MOG2 báo bừa 'có người' ở khung đầu tiên

Khung đầu MOG2 chưa có mô hình nền nên coi **cả cảnh** là tiền cảnh → một vùng khổng lồ →
điểm 'đầu' ở giữa-trên. Chỉ 1/60 khung, nhưng cơ chế giữ 8 khung ở `_smooth` kéo dài nó
~0,5 s — đủ để rổ Hứng Mưa nhảy sai chỗ và bắt nhầm giọt **ngay đầu lượt**.
Sửa: `PRESENCE_WARMUP = 8`. Đo lại: **1/60 → 0/60**.

### Lỗi 2 — MOG2 nuốt luôn người chơi vào nền

Giả định sai trong đợt sửa trước: thử nghiệm theo ca *"nền trống rồi người bước vào"*.
**Ca thật ngược lại — người chơi LUÔN đã ở trong khung trước khi lượt bắt đầu.**

Đo trên NEO One, người thật, 22 giây:

| `learning_rate` | Bám được | Số lần mất dấu | Dài nhất |
|---|---:|---:|---:|
| 0,001 (cũ) | 75,0% | 5 | **4,63 s** — hỏng game |
| **0,0001** | **100,0%** | **0** | 0,00 s |

Qua đúng đường game: **65,3% → 94,6%**.

### Giới hạn nền tảng của MOG2 — phải biết trước khi dùng lại

**MOG2 không thể phát hiện đối tượng đã có mặt lúc mô hình nền được khởi tạo.** Người đứng im
tuyệt đối là **vô hình** — đo ở mọi `learning_rate`, kể cả `0`: đều **0%**. Nó chỉ dùng được
vì Hứng Mưa **bắt người chơi nghiêng**. Biên độ quyết định tất cả:

| Biên độ nghiêng | Bám được | Mất dấu dài nhất |
|---|---:|---:|
| ±20 px | 74,0% | 0,53 s |
| ±40 px | 87,2% | 0,27 s |
| ±70 px | **92,8%** | 0,20 s |

Con số tổng hợp ±70 px (92,8%) khớp số đo máy thật (94,6%) — hai đường độc lập cùng kết quả.

> **Hệ quả thiết kế**: game nào cần bám người **không phụ thuộc cử động** thì MOG2 không phải
> lời giải. Khi đó NanoDet `person` (100%, 153,7 ms) là đường duy nhất đã đo được.

## 6e. Tối ưu vòng vẽ + kết luận thật về ghim core (2026-08-30)

Sau khi khâu nhận diện đã rẻ (7–24 ms), nút cổ chai chuyển sang **vòng vẽ**. Bóc tách thời
gian mỗi khung trên NEO One:

| Chặng | Trung vị | p95 |
|---|---:|---:|
| `src.read()` | 0,26 ms | 1,40 |
| `ctrl.update()` | 0,19 ms | 0,69 |
| **`renderer.draw()`** | **22,44 ms** | 26,44 |
| `display.flip()` | 7,01 ms | 12,78 |

Soi vào trong `draw()`:

| Thành phần | Gọi/khung | ms/khung |
|---|---:|---:|
| **`draw_cricket`** | **8,0** | **10,91** |
| blit nền 900×600 | 1,0 | 7,65 |
| `energy_glow` | 1,0 | 1,43 |
| tất cả phần còn lại | — | < 1 mỗi thứ |

`draw_cricket` **cấp phát một surface 150×150 mới mỗi lần gọi** rồi vẽ lại ~15 hình, kể cả
2 đường cong Catmull-Rom — 8 lần mỗi khung. Mà Bắt Dế gọi với `squash`/`wing`/`rot` **cố
định**, chỉ khác màu: tức vẽ đi vẽ lại đúng **3 hình**, 8 lần một khung, mọi khung.

**Cache theo (màu, squash, wing, góc, band)**, làm tròn góc 2° và wing 0,05 để cache không
phình khi hub xoay con Dế bằng `sin()`:

| | Trước | Sau |
|---|---:|---:|
| `draw()` | 22,44 ms | **10,8 ms** |
| Vẽ | 28,2 fps | **29,8 fps** |
| p95 mỗi khung | 41,4 ms | 38,0 ms |

Trần thật của vòng vẽ nay là **~37,6 fps**, nên trần 30 (đặt hồi vòng vẽ còn nặng) đã thành
nút thắt. Bảng đánh đổi:

| Trần | Vẽ | Nhận diện | Trễ mỗi khung |
|---:|---:|---:|---:|
| 30 | 29,7 fps | 21,7 Hz | 33,3 ms |
| **35** | **34,1 fps** | **20,8 Hz** | **28,8 ms** |
| 40 | 36,5 fps | 19,8 Hz | 26,9 ms |
| 60 | 37,1 fps | 19,3 Hz | 26,1 ms |

Chọn **35**: vẽ +15%, trễ giảm 4,5 ms, nhận diện chỉ mất 3,9%. Lên 40 thì lãi ít mà mất nhiều
hơn — ở trần 30 mỗi khung còn ~7 ms nhàn rỗi trả lại cho luồng thị giác, nâng trần là tiêu
dần chỗ nhàn rỗi đó.

### Ghim core: đo end-to-end thì gần như không đem lại gì

Chạy vòng lặp game thật, lặp 3 lần mỗi cấu hình, 10 s mỗi lần:

| Cấu hình | Vẽ | p95 |
|---|---:|---:|
| Vẽ tự do · thị giác `{2,3}` *(đang dùng)* | 28,22 fps | 41,4 ms |
| Chia hẳn: vẽ `{0,1}` · thị giác `{2,3}` | 27,97 fps | 42,1 ms |
| **Không ghim gì** | **28,41 fps** | 41,5 ms |
| Vẽ `{0}` · thị giác `{1,2,3}` | **22,7 fps** | 52,2 ms |

Và kể cả khi ép tải thị giác **nặng ~300 ms/lần** (như MediaPipe): có ghim 22,9–23,7 fps so
với không ghim 22,7–23,2 fps — các khoảng chồng nhau.

**Kết luận**: ghim core tốt nhất là vô hại, tệ nhất là hơi có hại. Lý do biện minh cho nó
(MediaPipe 312 ms ăn cả 4 core) đã biến mất khi thay bằng bộ nhận diện 7 ms. Vẫn **giữ lại
cơ chế** vì dưới tải nặng nó hơi dương và là van an toàn nếu ai đó ép dùng backend mediapipe
— nhưng **đừng trông đợi nó cứu hiệu năng**. Cấu hình sai (dồn vẽ vào 1 core) mới là thứ hại
thật: mất 20% fps.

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

Theo thứ tự quan trọng:

1. ✅ ~~Bỏ `FaceDetector` (Haar) cho Hứng Mưa~~ → đã thay bằng `PresenceDetector` (MOG2).
2. ✅ ~~Chống mất dấu tay đứng yên ở Đỡ Bóng~~ → đã thêm vết nhiệt cho `MotionDetector`.
3. ✅ ~~Nghiệm thu với người chơi thật~~ → đã đo, tìm ra 2 lỗi nữa (§6d), đã sửa.
4. **Đánh giá CẢM GIÁC CHƠI** ← việc quan trọng nhất còn lại. Đã biết: bám 94,6%, trễ
   7–24 ms. Chưa biết: chơi có sướng tay không. Cần người cầm máy chơi vài phút. — mọi số liệu độ bền hiện dùng hình tổng hợp, và số
   liệu A/B đo trong phòng không có người.
4. `_camera_candidates` lọc theo V4L2 capture caps thay vì dò tuần tự qua `cedrus`.
5. Ánh sáng phòng: đủ sáng thì camera lên 30 fps.
6. NanoDet-Plus-m 320 int8 (Apache-2.0, 100,6 ms) — dành cho **game vật thể mới**, không
   phải để thay các đường nhanh (§6c).

---

_Tài liệu liên quan: [`NeoAiSport-Plan.md`](NeoAiSport-Plan.md) · [`NEO-ONE-INSTALL.md`](NEO-ONE-INSTALL.md)_
