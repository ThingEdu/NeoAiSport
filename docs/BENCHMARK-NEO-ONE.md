# Benchmark model AI trên NEO One

> Đo **thật** trên máy NEO One, tất cả trong **một phiên duy nhất**, máy rảnh (load 0,15),
> nên các con số so sánh được với nhau. Cập nhật: 2026-08-22.
>
> Tài liệu này là **bảng số**. Phần lý do chọn/loại từng model nằm ở
> [`NeoAiSport-Perf.md`](NeoAiSport-Perf.md).

## 1. Máy và cách đo

| Mục | Giá trị |
|---|---|
| CPU | **Cortex-A53 ×4 @ 1,512 GHz**, governor `performance` |
| Cờ CPU | `fp asimd aes pmull sha1 sha2 crc32` — **không có `asimddp`** (int8 dot-product) |
| Sức mạnh fp32 đo được | **4,6–6,5 GFLOPS** cả 4 core (sgemm) |
| NPU | **không có** |
| RAM | 1970 MB · RSS đỉnh của tiến trình đo: **154 MB** |
| Runtime | ONNX Runtime 1.29, `CPUExecutionProvider`, `ORT_ENABLE_ALL` |
| Lượng tử hoá | **static QDQ, per-channel**, activation QUInt8 / weight QInt8 |

Mỗi model chạy ấm 1 lần rồi lấy **trung vị** của N lần đo. Đầu vào là tensor ngẫu nhiên —
đây là đo **thời gian tính**, không đo độ chính xác (độ chính xác ở §5).

## 2. Bốn luồng (dùng toàn máy)

| Họ | Cấu hình | MB | Nạp | **ms** | fps |
|---|---|---:|---:|---:|---:|
| **YOLO26** | pose 640 fp32 | 11,6 | 0,49 s | 1337,7 | 0,75 |
| | pose 320 fp32 | 11,4 | 0,46 s | 341,5 | 2,93 |
| | pose 320 int8 | 3,5 | 1,78 s | **138,8** | 7,21 |
| | pose 192 int8 | 3,5 | 1,80 s | **61,1** | 16,37 |
| | detect 320 fp32 | 9,4 | 0,37 s | 285,9 | 3,50 |
| | detect 320 int8 | 3,0 | 1,60 s | **118,5** | 8,44 |
| **NanoDet** | Plus-m 320 fp32 | 4,6 | 0,22 s | 187,6 | 5,33 |
| | **Plus-m 320 int8** | **1,5** | 1,04 s | **98,0** | **10,20** |
| | Plus-m 416 fp32 | 4,6 | 0,23 s | 305,6 | 3,27 |
| | Plus-m 416 int8 | 1,5 | 1,04 s | 151,5 | 6,60 |
| | Plus-m-1.5x 320 fp32 | 9,4 | 0,26 s | 301,5 | 3,32 |
| | Plus-m-1.5x 320 int8 | 2,8 | 1,07 s | 138,9 | 7,20 |
| **TinyGlyphNet** | 1 thẻ fp32 | 1,1 | 0,02 s | 6,2 | 161,6 |
| | 1 thẻ int8 | 0,3 | 0,04 s | **2,5** | 407,1 |
| | 8 thẻ một lô fp32 | 1,1 | 0,03 s | 41,7 | 24,0 |
| | **8 thẻ một lô int8** | **0,3** | 0,04 s | **11,2** | 89,0 |

## 3. Hai luồng — đúng cấu hình chạy game

Trong game, luồng thị giác bị **ghim vào core 2–3** để vòng vẽ không đói CPU
(`vision.pin_vision_thread`). Đây mới là con số triển khai thật:

| Họ | Cấu hình | ms (2 luồng) | so với 4 luồng |
|---|---|---:|---:|
| **YOLO26** | pose 320 int8 | 203,0 | +46% |
| | pose 192 int8 | 82,5 | +35% |
| | detect 320 int8 | 166,0 | +40% |
| **NanoDet** | **Plus-m 320 int8** | **136,8** | +40% |
| | Plus-m 416 int8 | 218,8 | +44% |
| | Plus-m-1.5x 320 int8 | 200,6 | +44% |
| **TinyGlyphNet** | 1 thẻ int8 | 3,4 | +36% |
| | 8 thẻ một lô int8 | 18,9 | +69% |

Mất khoảng **35–45%** khi bỏ một nửa số core — co giãn khá tuyến tính, trừ lô 8 thẻ
(+69%, vì lô lớn hưởng lợi nhiều hơn từ đa luồng).

## 4. int8 lãi bao nhiêu

| Model | fp32 | int8 | Lãi |
|---|---:|---:|---:|
| YOLO26 pose 320 | 341,5 | 138,8 | **2,46×** |
| YOLO26 detect 320 | 285,9 | 118,5 | **2,41×** |
| NanoDet Plus-m 320 | 187,6 | 98,0 | 1,91× |
| NanoDet Plus-m 416 | 305,6 | 151,5 | 2,02× |
| NanoDet Plus-m-1.5x 320 | 301,5 | 138,9 | 2,17× |
| TinyGlyphNet 1 thẻ | 6,2 | 2,5 | 2,48× |
| TinyGlyphNet 8 thẻ | 41,7 | 11,2 | **3,72×** |

Chỉ **1,9–3,7×**, thấp hơn hẳn mức 3–4× thường thấy — vì CPU này **không có `asimddp`**.
Trên chip ARM có dot-product (A55/A76 trở lên) con số sẽ cao hơn đáng kể.

Hai chi tiết dễ bỏ sót:

- **int8 nạp CHẬM hơn fp32 3–8 lần** (1,0–1,8 s so với 0,2–0,5 s) vì đồ thị QDQ nhiều node
  hơn. Với game khởi động nhanh thì đây là chi phí một lần đáng để ý.
- **Lô 8 thẻ lãi nhiều nhất** (3,72×) và hạ chi phí mỗi thẻ từ 2,5 xuống **1,41 ms**.
  Gom lô là thứ rẻ nhất có thể làm.

## 5. int8 có làm hỏng độ chính xác không

Đây là phần quan trọng nhất, và cũng là phần dễ bị bỏ qua nhất.

| Model | int8 giữ được độ chính xác? |
|---|---|
| **TinyGlyphNet** | ✅ **không mất gì** — 100,0% / 99,9% y hệt fp32 (2 280 mẫu) |
| **NanoDet** | ✅ lệch điểm trung bình **0,004–0,006**, đỉnh confidence giữ nguyên; **lượng tử hoá toàn đồ thị chạy ngay, không cần loại trừ node nào** |
| **YOLO26** | ⚠️ có mất, và có **bẫy chết người** |

### ⚠️ Bẫy: lượng tử hoá YOLO26 toàn đồ thị làm nó chết im lặng

Lượng tử hoá tĩnh cả đồ thị khiến YOLO26 trả về **conf tối đa = 0.000** — không phát hiện
gì, **nhưng vẫn chạy đủ tốc độ**. Nguyên nhân: đầu giải mã end-to-end NMS-free
(`TopK` / `GatherElements` / `Mod`) không chịu được int8.

Phải `nodes_to_exclude` ~10% node cuối. Khi đó conf 0,886/0,858 so với fp32 0,814/0,855 —
nhưng **lệch khớp tới 16,7 px** trên khung 320 ở ảnh khó, và detect **mất 1/4 vật** với lệch
hộp 53 px.

NanoDet không có vấn đề này vì đầu ra chỉ là tensor thô `(1, 2125, 112)`, phần giải mã nằm
ở hậu xử lý bên ngoài đồ thị.

> **Giới hạn của số liệu §5**: bộ hiệu chuẩn int8 chỉ có **10 ảnh**. Các con số độ chính xác
> ở đây là **giới hạn dưới**. Muốn dùng để ra quyết định sản phẩm thì cần **100–300 ảnh thật
> chụp từ chính giàn NEO One**, và một tập giữ lại để đo.

## 6. Đọc bảng này cho đúng

**Ba nhóm nhiệm vụ khác nhau — đừng so ms trực tiếp:**

| Model | Nhận vào | Trả ra | Chạy bao nhiêu lần |
|---|---|---|---|
| YOLO26-pose | cả khung | 17 khớp mỗi người | 1 lần/khung hình |
| YOLO26-detect · NanoDet | cả khung | hộp + lớp, 80 lớp COCO | 1 lần/khung hình |
| TinyGlyphNet | **một thẻ đã nắn** 64×64 | 1 trong 38 token | **1 lần MỖI THẺ** |

TinyGlyphNet 2,5 ms **không có nghĩa nó nhanh hơn NanoDet 39 lần** — nó làm việc nhỏ hơn
nhiều và cần một khâu tách thẻ chạy trước. Với 8 thẻ trên bàn, con số so được là
**11,2 ms cho cả 8** so với **98,0 ms** một lượt NanoDet.

**Và luôn có đường rẻ hơn mọi mạng nơ-ron ở đây:**

| Thuật toán thuần | ms |
|---|---:|
| OpenCV khác-khung 320×240 | **0,6–4,1** |
| `cv2.aruco` detectMarkers 640×480 | 13,5 |
| OpenCV MOG2 320×240 | 24,4 |

Mạng nơ-ron chỉ nên dùng cho việc mà những thứ trên **không làm được**.

## 7. Rút ra

1. **Ở việc detect, NanoDet thắng YOLO26 trên cả ba trục**: nhanh hơn (98,0 vs 118,5 ms),
   nhẹ hơn (1,5 vs 3,0 MB), lượng tử hoá không cần mẹo. Cộng thêm **Apache-2.0** so với
   **AGPL-3.0** — quyết định với repo MIT này.
2. **YOLO26 vẫn là lựa chọn duy nhất nếu cần khớp cơ thể** (pose 17 điểm); NanoDet không có
   pose. Ở 192 int8 nó chạy 61,1 ms / 16,4 fps — vùng chơi được, nhưng vướng giấy phép.
3. **TinyGlyphNet là bài học về đúng tầm**: 299K tham số, 26,3 MFLOPs, làm đúng một việc hẹp
   trên ảnh đã nắn — và đạt 100% trên tập test tổng hợp, so với 48–78% của tương quan mẫu.
4. **Đừng đo tốc độ mà quên đo đúng.** Bản int8 YOLO26 chết im lặng vẫn cho đúng con số ms
   đẹp. Nếu không kiểm đầu ra trên ảnh thật thì đã ship một model mù.

## 8. Chạy lại

```bash
python3 scripts/bench_models.py            # cần các file .onnx, xem đầu file
```

Model không nằm trong repo (tổng ~90 MB). Đầu `scripts/bench_models.py` ghi cách lấy/xuất
từng model.

---

_Tài liệu liên quan: [`NeoAiSport-Perf.md`](NeoAiSport-Perf.md) — vì sao chọn/loại từng model_
