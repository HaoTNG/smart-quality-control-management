# Kiến trúc tích hợp API giữa `t4_sqc` và `t4_sqc_kios`

> **Trạng thái:** Tài liệu đề xuất, chưa triển khai.
>
> **Ngày:** 2026-10-15
>
> **Mục tiêu:** tách `t4_sqc` thành backend/domain service và `t4_sqc_kios` thành kiosk client độc lập. `t4_sqc` là nguồn sự thật và là contract owner. Không sửa business logic hoặc session model của `t4_sqc` trong phạm vi kế hoạch này.

---

## 1. Quyết định kiến trúc

### 1.1 Nguyên tắc bắt buộc

1. `t4_sqc` là backend chuẩn duy nhất cho:
   - nhân viên KCS và xác thực nhân viên;
   - plan, product, document, phase, checklist;
   - RFID/lot resolution;
   - inspection, result, defect và repair state;
   - kiosk business session đang được backend sử dụng.
2. `t4_sqc_kios` không gọi trực tiếp:
   - `request.env[...]` của `t4_sqc`;
   - model Python của `t4_sqc`;
   - service nội bộ của `t4_sqc`;
   - PostgreSQL của backend.
3. `t4_sqc_kios` chỉ giao tiếp qua HTTP/JSON API ổn định của backend.
4. Session model của `t4_sqc` là chuẩn. Không ánh xạ ngược hoặc thay thế bằng `t4.sqc.kiosk.device.session` ở phía client.
5. Backend phải kiểm tra lại device, employee session, quyền và resource ở mỗi request mutation. Client không được xem token hoặc state cục bộ là bằng chứng hợp lệ.
6. Không dùng các route legacy làm contract mới.

### 1.2 Mục tiêu triển khai

Kiến trúc đích có thể chạy dưới dạng hai node/container độc lập:

```text
+-----------------------------+       HTTPS/JSON        +------------------------------+
| Kiosk node                  | ----------------------> | SQC backend node             |
| t4_sqc_kios client/runtime  |                          | Odoo + t4_sqc                |
| Browser/Chromium + static   |                          | PostgreSQL                   |
| UI state, device transport  | <---------------------- | Authentication + domain API  |
+-----------------------------+       JSON/events       +------------------------------+
                                                               |
                                                               | server-side HTTP
                                                               v
                                                    +--------------------------+
                                                    | RFID Gateway             |
                                                    +--------------------------+
```

` t4_sqc_kios ` không nhất thiết còn là một addon Odoo sau giai đoạn tách hoàn toàn. Cần phân biệt rõ:

- **Kiosk client:** JavaScript/XML/SCSS và lớp HTTP client, có thể đóng gói bằng Nginx hoặc một app web riêng.
- **Kiosk management adapter:** nếu còn cần quản lý terminal/enrollment trong Odoo, phần này phải gọi backend API; không được chứa domain KCS bản sao.
- **Backend:** Odoo chạy `t4_sqc`, sở hữu database và toàn bộ workflow nghiệp vụ.

Trong giai đoạn chuyển tiếp, hai addon có thể cùng chạy trong một Odoo process để giảm rủi ro. Tuy nhiên, code phải tuân theo HTTP boundary ngay từ đầu để sau này tách container không phải viết lại business flow.

---

## 2. Hiện trạng và vấn đề cần xử lý

### 2.1 Session chuẩn

Backend hiện có flow kiosk dựa trên session model:

```text
`t4.sqc.kiosk.session`
```

Các API backend login/logout/start/finish hiện đang dùng session này. Model:

```text
`t4.sqc.kiosk.device.session`
```

trong `t4_sqc_kios` không được coi là session tương đương. Nó là implementation/runtime hiện tại của kiosk addon và phải được loại khỏi business authentication khi chuyển sang API backend.

Kết luận:

- Không sửa `t4_sqc` để dùng `t4.sqc.kiosk.device.session`.
- Không để `t4_sqc_kios` tự tạo employee session local.
- Token nhận từ backend phải được lưu ở kiosk client và gửi lại trong request.
- Logout, revoke, expiry và kiểm tra device ownership đều do backend quyết định.

### 2.2 API backend đã có

Các route đã được audit trong `t4_sqc`:

| Nhóm | Method | Route hiện tại | Vai trò |
|---|---:|---|---|
| Config | POST | `/api/sqc/config` | API nội bộ cho Odoo user; không phải kiosk public contract |
| Inspection core | POST | `/api/sqc/inspection/scan` | Core inspection API, yêu cầu user auth |
| Inspection core | POST | `/api/sqc/inspection/<id>` | Lấy inspection |
| Inspection core | POST | `/api/sqc/inspection/<id>/cancel` | Hủy inspection |
| Check core | POST | `/api/sqc/check/<id>/answer` | Ghi answer/check, defect, note, image |
| Kiosk | GET | `/sqc-kiosk/context/<device_uid>` | Resolve kiosk/plan/product/document |
| Kiosk | POST | `/login/<device_uid>` | Đăng nhập nhân viên kiosk |
| Kiosk | POST | `/logout/<device_uid>` | Thu hồi session nhân viên |
| Kiosk | POST | `/inspection/start/<device_uid>` | Resolve RFID và tạo/resume inspection |
| Kiosk | POST | `/inspection/finish/<device_uid>` | Ghi kết quả và hoàn tất inspection |

Các route mới ở trên đã có business flow gần đầy đủ nhưng chưa được xem là contract production cho hai node độc lập vì còn các điểm cần chuẩn hóa: prefix/version, token transport, status code, error schema, idempotency, CORS/origin và session integration.

### 2.3 Route không dùng cho kiến trúc mới

Không dùng làm contract mới:

- `/api/kcs-kiosk/*` legacy;
- route trực tiếp gọi model/service từ `t4_sqc_kios`;
- route phụ thuộc vào database ID hoặc model name trong frontend;
- route cho phép UUID tự nó thay thế device credential;
- route cho phép unknown EPC tự động tạo lot nếu policy whitelist chưa cho phép.

---

## 3. Contract API đích

### 3.1 Quy tắc chung

Base URL được cấu hình ở kiosk node, ví dụ:

```text
https://sqc-backend.example.com
```

Tất cả API mới dùng prefix:

```text
/api/v1/kiosk
```

Response thành công:

```json
{
  "ok": true,
  "status": "OK",
  "data": {},
  "trace_id": "..."
}
```

Response lỗi:

```json
{
  "ok": false,
  "error_code": "SESSION_EXPIRED",
  "message": "Phiên đăng nhập đã hết hạn",
  "details": {},
  "trace_id": "..."
}
```

Quy tắc:

- `error_code` là mã ổn định để frontend xử lý; `message` chỉ để hiển thị.
- Không trả traceback, SQL error, model name hoặc secret.
- Mọi response có `trace_id` để đối soát log giữa hai node.
- Mutation quan trọng nhận `Idempotency-Key`.
- Dùng HTTP status phù hợp: `200`, `201`, `400`, `401`, `403`, `404`, `409`, `422`, `429`, `500`.
- Backend không tin `device_uid`, employee ID, product ID hoặc EPC do client tự gửi nếu chưa resolve từ credential/session hợp lệ.
- Token phải là opaque random token; không dùng UUID thiết bị làm token.

### 3.2 Device attestation và device session

Nếu device module vẫn sở hữu hardware registry, backend cần một adapter rõ ràng để resolve hardware UUID. API contract đề xuất:

```text
POST /api/v1/kiosk/device/attest
```

Request:

```json
{
  "hardware_uuid": "...",
  "client_version": "...",
  "boot_id": "...",
  "capabilities": {}
}
```

Response khi được phép:

```json
{
  "ok": true,
  "status": "DEVICE_READY",
  "data": {
    "device_session": "opaque-token",
    "device": {
      "id": "opaque-or-public-id",
      "hardware_uuid": "...",
      "terminal_type": "kcs"
    },
    "next": "LOGIN"
  },
  "trace_id": "..."
}
```

Response khi cần enrollment:

```json
{
  "ok": true,
  "status": "ENROLLMENT_REQUIRED",
  "data": {"challenge_id": "...", "next": "ENROLL"},
  "trace_id": "..."
}
```

Quy tắc bảo mật:

- UUID chỉ là device identification, không phải secret.
- Nếu chưa có secure hardware attestation thì phải ghi rõ giới hạn này.
- Backend phải kiểm tra active/disabled/revoked ở server.
- Device session phải có expiry, revoke và audit.
- Nếu dùng cookie, cookie phải được phát hành bởi backend; nếu dùng bearer token, lưu an toàn ở kiosk runtime và không log token.

### 3.3 Enrollment

```text
POST /api/v1/kiosk/device/enroll
```

Request:

```json
{
  "challenge_id": "...",
  "enrollment_code": "...",
  "hardware_uuid": "..."
}
```

Enrollment code phải one-time, có expiry, scope theo terminal type/category, không lưu plaintext và bị consume nguyên tử. Response trả device session mới. Kiosk không tự ghi device registry hoặc tự quyết định category.

### 3.4 Employee login/logout

```text
POST /api/v1/kiosk/auth/login
POST /api/v1/kiosk/auth/logout
POST /api/v1/kiosk/auth/heartbeat
```

Login request:

```json
{
  "employee_code": "...",
  "password": "..."
}
```

Headers:

```text
Authorization: Bearer <device-session>
X-Trace-Id: <client-generated-id>
```

Response:

```json
{
  "ok": true,
  "status": "AUTHENTICATED",
  "data": {
    "employee_session": "opaque-token",
    "expires_at": "...",
    "employee": {"id": "...", "name": "...", "avatar_url": "..."}
  },
  "trace_id": "..."
}
```

Backend session phải là session model chuẩn của `t4_sqc`. Nếu backend hiện trả token gắn với `t4.sqc.kiosk.session`, kiosk chỉ giữ token đó; không tạo `t4.sqc.kiosk.device.session` thay thế.

### 3.5 Context

```text
GET /api/v1/kiosk/context
```

Backend resolve theo device session, không nhận `device_uid` đơn độc. Data nên gồm:

- device status/capability;
- employee authentication status;
- active plan;
- product/variant;
- document metadata và ảnh;
- checklist/phase metadata;
- server time và config cần cho UI.

Không trả toàn bộ database record. Chỉ trả DTO ổn định phục vụ kiosk.

### 3.6 RFID và inspection start

```text
POST /api/v1/kiosk/inspections/start
```

Request:

```json
{
  "epc": "...",
  "client_scan_id": "..."
}
```

Backend phải:

1. normalize EPC;
2. kiểm tra RFID whitelist/policy;
3. ghi accepted/rejected audit;
4. resolve stock lot/product theo policy backend;
5. block tag revoked/unknown nếu whitelist đang bật;
6. tạo hoặc resume inspection;
7. trả context inspection và trace ID.

Không để kiosk tự resolve product, tự tạo lot hoặc tự bỏ qua tag policy.

### 3.7 Check answer

```text
POST /api/v1/kiosk/inspections/{inspection_id}/checks/{check_id}/answer
```

Request chứa answer, quantity, note, image metadata và location points. Backend kiểm tra inspection/session ownership và validate payload. Request cần idempotency key vì kiosk có thể retry khi mạng chập chờn.

### 3.8 Finish

```text
POST /api/v1/kiosk/inspections/{inspection_id}/finish
```

Request chứa kết quả cuối cùng hoặc snapshot cần thiết theo contract backend. Backend là nơi:

- chốt các check;
- tạo/cập nhật `t4.sqc.result`;
- tạo defect result;
- cập nhật lot/inspection state;
- tạo repair task khi có FAIL;
- chống finish lặp.

Nếu inspection đã finish trước đó, backend trả kết quả idempotent thay vì tạo result thứ hai.

### 3.9 History, state và cancel

Nên có các API versioned riêng:

```text
GET  /api/v1/kiosk/inspections/{id}
POST /api/v1/kiosk/inspections/{id}/cancel
GET  /api/v1/kiosk/history?epc=...
GET  /api/v1/kiosk/document-image/{document_id}?side=front
```

`state` dùng để khôi phục UI sau reload. Kiosk không tự suy ra state nghiệp vụ từ local storage.

---

## 4. Phân tách trách nhiệm

| Trách nhiệm | `t4_sqc` backend | `t4_sqc_kios` client |
|---|---|---|
| Employee/session chuẩn | Sở hữu, tạo, revoke, expiry | Lưu token tạm và hiển thị trạng thái |
| Device authorization | Kiểm tra server-side | Gửi hardware identity/device session |
| Plan/document/checklist | Resolve và validate | Render |
| RFID Gateway | Gọi gateway, normalize, whitelist | Không gọi gateway trực tiếp |
| Inspection/result | Mutation và transaction | Gửi command, render response |
| Retry/idempotency | Enforce | Gửi key ổn định khi retry |
| Error policy | Status/error code/trace ID | Map lỗi sang UI |
| Database | Sở hữu | Không truy cập |
| Audit | Ghi audit nghiệp vụ | Gửi client correlation ID |

---

## 5. Kế hoạch triển khai theo giai đoạn

### Phase 0 — Chốt contract, chưa đổi behavior

- [ ] Chốt `t4_sqc` session model là `t4.sqc.kiosk.session`.
- [ ] Lập bảng mapping request/response hiện tại sang DTO API v1.
- [ ] Chốt token transport: bearer, secure cookie hoặc kết hợp.
- [ ] Chốt device identity: `hardware_uuid`, device session và lifecycle.
- [ ] Chốt error code, HTTP status, trace ID và idempotency rules.
- [ ] Chốt CORS, HTTPS, allowed origins và timeout.
- [ ] Không sửa `t4_sqc` business model trong phase này.

### Phase 1 — Tạo client adapter trong `t4_sqc_kios`

- [ ] Tạo một lớp HTTP client duy nhất trong kiosk.
- [ ] Di chuyển mọi call backend vào lớp client này.
- [ ] UI chỉ gọi các method như `getContext()`, `login()`, `startInspection()`, `answerCheck()`, `finishInspection()`.
- [ ] Xóa các call trực tiếp tới model/service backend.
- [ ] Giữ endpoint hiện tại như adapter tạm thời nếu cần, nhưng code client không biết implementation bên trong.
- [ ] Thêm timeout, retry có giới hạn và xử lý `401/409/422`.
- [ ] Không retry tự động các mutation nếu chưa có idempotency key.

### Phase 2 — Chuẩn hóa backend API trong `t4_sqc`

- [ ] Đặt route dưới `/api/v1/kiosk/*` hoặc tạo compatibility layer từ route hiện tại.
- [ ] Chuẩn hóa response envelope và error code.
- [ ] Bind mọi request vào device session và employee session chuẩn.
- [ ] Bổ sung kiểm tra device credential không cho UUID làm secret.
- [ ] Bổ sung idempotency cho start, answer và finish.
- [ ] Bổ sung cancel/state/history nếu frontend cần.
- [ ] Không phá route legacy cho tới khi client mới đã chuyển hoàn toàn.

### Phase 3 — Loại bỏ session/domain duplicate ở `t4_sqc_kios`

- [ ] Đánh dấu `t4.sqc.kiosk.device.session` không còn là authentication source.
- [ ] Ngừng tạo session employee local trong runtime flow.
- [ ] Chỉ giữ model này nếu còn mục đích audit/compatibility rõ ràng; nếu không thì migration/deprecate riêng.
- [ ] Loại các import model/service `t4_sqc` khỏi client business path.
- [ ] Kiểm tra manifest để kiosk client không bắt buộc cài toàn bộ backend khi chạy standalone.

### Phase 4 — Tách deployment

Có hai lựa chọn triển khai kiosk node:

**A. Static kiosk app:**

- build asset của `t4_sqc_kios`;
- serve bằng Nginx/container nhỏ;
- cấu hình `SQC_API_BASE_URL` qua environment/runtime config;
- browser gọi backend qua HTTPS.

**B. Kiosk BFF/adapter:**

- chạy một service nhỏ trước backend;
- browser gọi BFF cùng origin;
- BFF quản lý CORS, token relay, rate limit và telemetry;
- BFF không sở hữu business state và không truy cập PostgreSQL.

Khuyến nghị bắt đầu bằng A nếu browser có thể gọi API backend an toàn. Chọn B nếu cần giữ secret server-side, cần network isolation hoặc cần chuẩn hóa nhiều loại device.

### Phase 5 — Cutover và cleanup

- [ ] Chạy contract tests trên backend độc lập.
- [ ] Chạy integration tests từ kiosk node độc lập.
- [ ] So sánh result/state trước và sau migration.
- [ ] Chuyển frontend sang API v1.
- [ ] Theo dõi error/trace ID và session revoke.
- [ ] Tắt route legacy sau thời gian deprecation.
- [ ] Không xóa session/model legacy khi chưa có migration và dữ liệu rollback.

---

## 6. Kiểm thử bắt buộc

### Contract tests

- context khi device hợp lệ, disabled, revoked và hết hạn;
- login đúng/sai, lockout, employee đã đăng nhập ở máy khác;
- logout và token không dùng lại được;
- token hết hạn/revoke trả đúng `401`;
- response không phụ thuộc tên model hoặc schema ORM;
- mọi mutation trả `trace_id` và error code ổn định.

### Integration tests

- boot/attest/enrollment;
- login → context → scan → start → answer → finish;
- finish PASS;
- finish FAIL và tạo repair task;
- reload/state recovery;
- duplicate start/answer/finish với cùng idempotency key;
- retry sau timeout không nhân đôi result;
- RFID unknown/revoked/đã gắn product khác;
- device/session bị revoke giữa flow;
- backend không truy cập được hoặc trả 5xx;
- hai kiosk đồng thời dùng cùng employee/tag.

### Security tests

- UUID không thể dùng thay token;
- không đọc được dữ liệu của device khác bằng cách đổi path/ID;
- không dùng employee token cho device khác;
- không log bearer token, password hoặc enrollment code;
- CORS chỉ cho phép origin được cấu hình;
- rate limit login và RFID;
- HTTPS bắt buộc ở môi trường production.

---

## 7. Rủi ro và quyết định cần chốt

| Rủi ro | Hướng xử lý |
|---|---|
| Kiosk client vẫn phụ thuộc package Odoo | Tách asset/client khỏi addon backend; giữ adapter transition trong thời gian ngắn |
| Session model bị nhân đôi | Lấy `t4.sqc.kiosk.session` làm chuẩn; deprecate session local |
| API hiện tại dùng route/version khác nhau | Tạo compatibility layer, sau đó cutover sang `/api/v1/kiosk/*` |
| UUID bị dùng như secret | Bắt buộc device session/token riêng; UUID chỉ là identifier |
| Unknown EPC tự tạo lot | Chốt RFID whitelist policy trước khi bật production |
| Browser gọi khác origin | HTTPS + CORS allowlist hoặc dùng BFF |
| Mất mạng khi finish | Idempotency key, retry có kiểm soát và state recovery |
| `t4_sqc_kios` vẫn import `t4_sqc` do manifest | Tách client package hoặc giữ một transition package chỉ chứa UI/HTTP client |
| Hai node không cùng database | Mọi dữ liệu backend phải đi qua API; không dùng shared filesystem/DB |

Các quyết định cần được xác nhận trước khi code:

1. Kiosk node là static web app hay BFF/service riêng?
2. Device registry thuộc `t4_sqc`, module thiết bị của team khác hay một service riêng?
3. Token là bearer hay secure cookie theo backend domain?
4. Có bật RFID whitelist ngay trong đợt đầu hay rollout sau?
5. Cần backward compatibility với route `/api/kcs-kiosk/*` trong bao lâu?
6. `t4.sqc.kiosk.device.session` có được giữ để audit hay sẽ migrate và loại bỏ?

---

## 8. Tiêu chí hoàn thành

Giải pháp được xem là hoàn thành khi:

- `t4_sqc_kios` không gọi trực tiếp model/service/ORM của `t4_sqc` trong runtime business flow;
- `t4_sqc` vẫn là owner duy nhất của `t4.sqc.kiosk.session` và workflow inspection/result;
- kiosk chạy được khi backend ở container/node khác chỉ qua HTTPS/JSON;
- browser không gọi trực tiếp PostgreSQL hoặc RFID Gateway;
- device UUID không được coi là credential;
- login/logout/start/answer/finish có contract, timeout, error code, trace ID và idempotency;
- restart/reload/revoke/duplicate request không làm mất hoặc nhân đôi state nghiệp vụ;
- contract và integration tests chạy được trong CI;
- route legacy chỉ còn compatibility/deprecation, không còn là dependency của UI mới.

---

## 9. Thứ tự thực hiện được khuyến nghị

```text
1. Chốt session + token + device identity
2. Chốt DTO/error/idempotency contract
3. Viết contract tests cho backend hiện tại
4. Tạo HTTP client abstraction trong t4_sqc_kios
5. Chuyển UI từng flow: context -> login -> start -> answer -> finish
6. Chuẩn hóa route backend thành /api/v1/kiosk/*
7. Bỏ direct ORM/service dependency khỏi kiosk runtime
8. Bổ sung security/RFID policy và audit
9. Đóng gói kiosk node độc lập
10. Chạy cutover, theo dõi, rồi deprecate route cũ
```

Không nên bắt đầu bằng việc tách container trước khi hoàn tất bước 1–4. Nếu tách deployment trước nhưng vẫn giữ direct ORM hoặc session local, hệ thống chỉ “tách hình thức” và sẽ phải viết lại khi backend thực sự chạy ở node khác.

---

## 10. Tiến độ triển khai hiện tại

Đợt đầu đã được triển khai theo hướng **chuyển dần các operation đã có backend API**:

- Thêm HTTP transport boundary trong `t4_sqc_kios/static/src/kiosk/kiosk_api_client.js`.
- UI kiosk mặc định dùng `api_mode=backend` cho các operation đã có route tương ứng trong `t4_sqc`.
- Các operation chưa có backend contract tương ứng vẫn tự động dùng route legacy của `t4_sqc_kios`.
- Đã chuyển qua backend: context, login, logout và inspection start từ thao tác RFID.
- `backend_api_url` có thể để trống khi backend cùng origin; nếu khác origin thì cấu hình URL đầy đủ.
- Chưa chuyển inspection finish vì payload hiện tại của UI chưa tương thích đầy đủ với DTO `results` của backend.

Thứ tự chuyển tiếp theo operation:

1. `context` — cần chuẩn hóa DTO context và cơ chế device token.
2. `login/logout` — cần xác nhận đầy đủ payload PIN/password và token của `t4.sqc.kiosk.session`.
3. `inspection/start` — cần thống nhất RFID/lot policy và response checklist.
4. `check/answer` — cần route backend tương ứng hoặc adapter backend rõ ràng.
5. `inspection/finish` — cần idempotency và xác nhận response result/repair.

Mỗi operation chỉ được bật backend mode sau khi có contract test và kiểm thử rollback về legacy mode.
