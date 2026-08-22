# NeoAiSport

Nền tảng **game thể thao thị giác AI** trên **NEO**: chơi bằng **cơ thể** (bàn tay, cử chỉ,
khuôn mặt, đầu, tư thế) qua **camera** — không cần tay cầm. Cùng vũ trụ **Dế Foundation**
(mascot con Dế) với [NeoArcade](https://github.com/ThingEdu/NeoArcade) & [DeBlue](https://deblue.vercel.app).

![Màn tổng NeoAiSport](docs/img/hub.png)

> _Khi chơi, nền là **hình webcam** của người chơi; ảnh dưới chụp ở chế độ nền cỏ/sân để thấy rõ phần tử game._

| | |
|---|---|
| **Bắt Dế** — vẫy tay bắt đàn Dế (quầng sáng năng lượng ở tay) | **Hứng Mưa** — nghiêng người, rổ theo bạn hứng giọt |
| ![Bắt Dế](docs/img/batde.png) | ![Hứng Mưa](docs/img/huongmua.png) |
| **Đỡ Bóng** — đấu 2 người, bóng nảy ở vạch giữa | |
| ![Đỡ Bóng](docs/img/dobong.png) | |

## Game

| Game | Mô hình AI | Vận động | Trạng thái |
|------|-----------|----------|-----------|
| **Bắt Dế** | HandLandmarker (bàn tay) | vẫy tay bắt đàn Dế | ✅ |
| **Hứng Mưa** | PoseLandmarker (đầu/thân) | nghiêng người hứng giọt | ✅ |
| **Đỡ Bóng** | HandLandmarker (bàn tay) | vung tay giữ bóng trên không | ✅ |
| Mặt Cười · Cử Chỉ · trò chơi dân gian | Face / Gesture / Pose | biểu cảm, cử chỉ, toàn thân | 💡 |

> _Ball Dế (đá penalty bằng chân) đã bỏ — bám bàn chân qua Pose không đủ ổn định trong phòng chật. Sẽ cân nhắc lại với tín hiệu thân/gối ổn định hơn._

→ Phân tích & quy hoạch: [`docs/NeoAiSport-Plan.md`](docs/NeoAiSport-Plan.md)
→ Cài đặt trên thiết bị: [`docs/NEO-ONE-INSTALL.md`](docs/NEO-ONE-INSTALL.md) (**NEO One** ARM64/Armbian — gồm công thức mediapipe lean)
→ Hiệu năng & lựa chọn backend: [`docs/NeoAiSport-Perf.md`](docs/NeoAiSport-Perf.md)

## Chạy

```bash
make install        # đầy đủ (mediapipe + opencv-contrib + pygame)
make install-lean   # gọn cho ARM/NEO: tránh trùng opencv (headless)
make run            # màn tổng — chọn game thị giác (Bắt Dế / Hứng Mưa / Đỡ Bóng)
make run-batde      # Bắt Dế bằng camera
make run-mouse      # Bắt Dế bằng chuột (không cần webcam)
make test           # 20 test engine (3 game)
```
Hoặc: `python -m neoaisport.hub` · `… .batde.app` · `… .huongmua.app` · `… .dobong.app`
(thêm `--source mouse` để chơi bằng chuột khi không có webcam)
Lần đầu macOS hỏi quyền **Camera** → cho phép. (Cảnh báo `Class SDL... in both` chỉ có ở macOS, vô hại.)

## Cấu trúc

```
src/neoaisport/
  config.py            # hằng số + palette Dế Foundation
  vision → input/vision.py  # HandCamera (webcam + MediaPipe HandLandmarker) / MouseHands
  batde/               # Bắt Dế: game.py (thuần) + render.py + app.py
  ui/                  # sprites (con Dế) · widgets · sound  (vendor brand kit)
  storage/db.py        # leaderboard SQLite
  hub.py               # màn tổng chọn game thị giác
  assets/              # logo + hand_landmarker.task (7.5MB, offline)
tests/
```

## Ngăn xếp
Python 3.11+ · pygame-ce · **MediaPipe Tasks** (Hand/Pose) · **OpenCV** · SQLite.

### Hai backend thị giác

| Backend | Dùng gì | Chi phí trên NEO One | Khi nào |
|---|---|---:|---|
| `mediapipe` | HandLandmarker · PoseLandmarker | 312–650 ms/khung | Mac/PC — chính xác nhất |
| `opencv` | MotionDetector · PresenceDetector | **7,1 / 24,0 ms** | **mặc định trên ARM** |

Game chỉ cần *một điểm 2D mỗi người* (tay ở đâu, đầu ở đâu), nên trên máy yếu backend `opencv`
nhanh hơn **13–44×** mà chơi mượt hơn hẳn. Chọn bằng `NEOAISPORT_VISION=auto|mediapipe|opencv`.

> 📊 **Báo cáo mô hình AI trên NEO One** — số đo thật trên máy cho MediaPipe / YOLO26 /
> NanoDet / OpenCV, ngân sách từng khung hình, nghiệm thu với người chơi thật, và lý do
> **không chọn YOLO26** (giấy phép AGPL-3.0 xung đột với repo MIT này, chứ không phải vì
> tốc độ): [`docs/NeoAiSport-Perf.md`](docs/NeoAiSport-Perf.md).
>
> 📈 **Bảng số thuần** — 16 cấu hình NanoDet / YOLO26 int8 / TinyGlyphNet đo cùng một phiên
> trên NEO One, kèm script chạy lại: [`docs/BENCHMARK-NEO-ONE.md`](docs/BENCHMARK-NEO-ONE.md).
