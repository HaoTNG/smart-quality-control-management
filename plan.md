# SQC/Kiosk — Kế hoạch kiến trúc backend, frontend và whitelist

> **Ngày:** 2026-10-02  
> **Căn cứ:** source hiện tại trong workspace; `t4_sqc` đang ở branch `test`, commit `148eefb`, tracking `origin/test`.  
> **Phạm vi:** định hướng lại backend `t4_sqc`, frontend `t4_sqc_kios` và hợp đồng API giữa hai phần. Module quản lý thiết bị vật lý đang do team khác phát triển và được xem là một dependency bên ngoài.

---

## 1. Mục tiêu nghiệp vụ mới

Kiosk là frontend chạy trên một thiết bị vật lý. Khi thiết bị khởi động:

1. Thiết bị tự mở **một URL backend mặc định**.
2. Thiết bị gửi lên frontend/backend **hardware UUID** của chính thiết bị.
3. Backend đối chiếu UUID với danh sách thiết bị được phép sử dụng (**device whitelist**).
4. Nếu UUID hợp lệ và thiết bị đang active, thiết bị được phép tiếp tục.
5. Nếu UUID chưa đăng ký, bị disable, bị revoke hoặc không hợp lệ, kết nối bị từ chối.
6. Nếu thiết bị hợp lệ nhưng chưa được cấu hình, frontend hiển thị màn hình nhập mã xác thực/enrollment code.
7. Nếu thiết bị đã cấu hình, frontend đi thẳng đến màn hình đăng nhập nhân viên KCS.
8. Sau khi đăng nhập, kiosk gọi API backend để thực hiện inspection, đọc RFID, checklist, repair/recheck và finalize result.

Ngoài device whitelist còn có **RFID whitelist**:

- Chỉ RFID/tag đã đăng ký mới được sử dụng trong flow KCS.
- Một tag có thể được tái sử dụng nhiều lần.
- Mỗi lần sử dụng phải tạo được lịch sử/truy vết: tag nào, sản phẩm nào, thiết bị nào, nhân viên nào, thời gian nào, inspection/result nào.
- Tag lạ, chưa đăng ký hoặc bị revoke phải bị từ chối trước khi bắt đầu inspection.
- RFID identity không được dùng thay cho device identity; hai whitelist là hai policy độc lập.

---

## 2. Hiện trạng code hiện tại

### 2.1 Phân chia module hiện tại

| Thành phần | Hiện trạng |
|---|---|
| `t4_sqc` | Domain KCS: defect, document, plan, phase, inspection, result, legacy kiosk models và core JSON-RPC controllers. Version `19.0.1.7.0`. |
| `t4_sqc_kios` | Kiosk runtime: frontend Owl/JS/XML/SCSS, terminal enrollment, session nhân viên, RFID gateway client và repair flow. Version `19.0.1.5.5`. |
| Device module | Đang do team khác phát triển; chưa coi là một phần implementation của plan này. |
| Docker | Odoo 19 + PostgreSQL 16; `./addons` mount vào `/mnt/extra-addons`. |

### 2.2 Những gì đang đúng hướng

- Đã có hai module riêng về mặt package.
- `t4_sqc_kios` đã có frontend kiosk hard-coded, không dùng Screen Builder.
- Đã có route terminal `/sqc-kiosk`, enrollment code và cookie `sqc_terminal_token`.
- Đã có model runtime `t4.sqc.kiosk.device` với `device_uid`, `pairing_state`, `setup_state`, `terminal_token_hash`.
- Đã có service RFID hỗ trợ hardware gateway và virtual simulator.
- Đã có session cho device, employee, inspection và RFID.
- Controller kiosk cũ trong `t4_sqc` không được import, nên không đăng ký route runtime cũ.

### 2.3 Những điểm chưa phù hợp với flow mới

1. **Device identity hiện chưa phải hardware UUID thuần túy.** `device_uid` hiện được dùng như UUID kiosk trong Odoo và có thể được sinh bởi server. Target phải nhận UUID từ thiết bị lúc boot và đối chiếu với whitelist.
2. **Flow hiện tại lấy device theo path URL và có thể mở trực tiếp** `/kcs-kiosk/<device_uid>`. Đây không đủ để chứng minh request đến từ thiết bị thật.
3. **`/api/kcs-kiosk/setup/<device_uid>` hiện cho phép ghi `backend_url` và `auth_code` trực tiếp** vào kiosk; flow mới phải dùng enrollment/one-time code, policy whitelist và xác minh server-side.
4. `t4_sqc_kios` đang import service và model liên quan trực tiếp trong cùng Odoo process; chưa có boundary API rõ ràng giữa backend domain và kiosk frontend.
5. Kiosk login hiện dùng model `t4.sqc.kiosk.employee` trực tiếp; target phải gọi API backend.
6. RFID hiện resolve qua `stock.lot`/inspection flow nhưng chưa có lớp RFID whitelist bắt buộc trước khi tạo inspection.
7. Chưa có audit model/API thống nhất cho mọi lần device authentication và RFID usage.
8. Tên module hiện là `t4_sqc_kios`; cần thống nhất naming với PM/team. Nếu đổi tên thành `t4_sqc_kiosk`, phải có migration/compatibility plan, không đổi tùy tiện trong cùng một release.

---

## 3. Kiến trúc target

### 3.1 Bốn boundary cần phân biệt

```text
[Physical Device / Device Module]
             |
             | boot URL + hardware_uuid
             v
[ Kiosk Frontend: t4_sqc_kios ]
             |
             | versioned HTTP/JSON API only
             v
[ SQC Backend API + Domain: t4_sqc ]
             |
             +--> Device whitelist adapter/API
             +--> RFID whitelist + traceability
             +--> Inspection / Result domain
             +--> PostgreSQL
```

` t4_sqc_kios ` là frontend/client runtime. ` t4_sqc ` là backend/domain và nguồn sự thật nghiệp vụ. Module thiết bị của team khác sở hữu phần đăng ký/metadata phần cứng, nhưng backend SQC phải có một interface/adapter ổn định để kiểm tra device whitelist.

### 3.2 Quy tắc phụ thuộc bắt buộc

- Frontend kiosk **không import model/service Python của `t4_sqc`** để thực hiện nghiệp vụ.
- Frontend kiosk **không truy cập ORM/database**.
- Frontend kiosk chỉ gọi API versioned, ví dụ `/api/v1/kiosk/*`.
- Backend `t4_sqc` không import JavaScript/UI của kiosk để thực hiện domain logic.
- Các model dùng chung giữa hai module không được dùng như một API ngầm. Nếu còn cần model legacy, phải đặt sau service/API boundary và đánh dấu deprecated.
- RFID Gateway là integration phía backend; browser không gọi trực tiếp reader/gateway.
- Mọi API từ kiosk phải gửi `hardware_uuid` hoặc device session đã được backend xác minh; không tin `device_uid` trong URL một cách độc lập.

> **Lưu ý thực thi:** hai addon có thể vẫn chạy trong cùng một Odoo process, nhưng boundary phải được thiết kế như boundary HTTP thật. Không dùng việc “cùng process” làm lý do gọi hàm/model trực tiếp.

### 3.3 Quyền sở hữu dữ liệu

| Dữ liệu | Owner đề xuất | Kiosk được phép |
|---|---|---|
| Device registry/metadata phần cứng | Module thiết bị/team thiết bị | Chỉ gửi hardware UUID và nhận capability/status |
| Device whitelist/policy sử dụng SQC | `t4_sqc` hoặc backend policy module | Gọi check/attestation API |
| Enrollment code | Backend policy/device integration | Nhập code, không tự validate |
| RFID whitelist | `t4_sqc` | Gọi resolve/authorize API |
| RFID usage history | `t4_sqc` | Gửi usage event và nhận trace ID |
| Plan/document/checklist/inspection/result | `t4_sqc` | Gọi API nghiệp vụ |
| UI/session state | `t4_sqc_kios` | Quản lý state hiển thị; không phải nguồn sự thật |

---

## 4. Boot flow và device whitelist

### 4.1 Flow target

```mermaid
sequenceDiagram
    participant Device as Thiết bị vật lý
    participant Kiosk as t4_sqc_kios frontend
    participant API as t4_sqc API
    participant Registry as Device module/registry
    participant DB as PostgreSQL

    Device->>Kiosk: Mở default URL + hardware_uuid
    Kiosk->>API: POST /api/v1/kiosk/devices/attest
    API->>Registry: Resolve hardware_uuid
    Registry-->>API: device status/capability/whitelist policy
    API->>DB: Ghi device authentication audit
    alt UUID không tồn tại hoặc bị revoke/disable
        API-->>Kiosk: 403 DEVICE_NOT_ALLOWED
        Kiosk-->>Device: Màn hình từ chối kết nối
    else UUID hợp lệ nhưng chưa enrollment
        API-->>Kiosk: 200 ENROLLMENT_REQUIRED + challenge
        Kiosk-->>Device: Màn hình nhập mã xác thực
        Device->>Kiosk: Nhập one-time enrollment code
        Kiosk->>API: POST /api/v1/kiosk/devices/enroll
        API->>DB: Consume code + tạo device session
        API-->>Kiosk: Device session + READY/LOGIN
    else UUID hợp lệ và đã cấu hình
        API-->>Kiosk: 200 READY + device session
        Kiosk-->>Device: Màn hình đăng nhập nhân viên
    end
```

### 4.2 Quy tắc bắt buộc

- Default URL phải là URL ổn định, có thể cấu hình theo môi trường, ví dụ `/kiosk` hoặc `/sqc-kiosk`.
- `hardware_uuid` phải do device runtime cung cấp, không lấy từ query string do người dùng tự nhập.
- API phải phân biệt rõ các trạng thái:
  - `DEVICE_NOT_FOUND`
  - `DEVICE_NOT_ALLOWED`
  - `DEVICE_DISABLED`
  - `DEVICE_REVOKED`
  - `ENROLLMENT_REQUIRED`
  - `DEVICE_READY`
- Không trả thông tin nhạy cảm hoặc danh sách toàn bộ whitelist cho frontend.
- Không dùng HTTP 200 cho thiết bị bị từ chối; tối thiểu dùng `401/403` theo nguyên nhân.
- Enrollment code phải one-time, có expiry, có scope, có audit và bị vô hiệu hóa sau khi dùng.
- Device session phải có expiry/revocation và gắn với hardware UUID đã attestation.
- Nếu chỉ có UUID mà chưa có secure hardware attestation, tài liệu phải ghi rõ đây là **device identification**, chưa phải cryptographic proof of hardware.

### 4.3 Hợp đồng API đề xuất

```text
POST /api/v1/kiosk/devices/attest
Request:
{
  "hardware_uuid": "HW-...",
  "client_version": "...",
  "capabilities": {...},
  "boot_id": "..."
}

Response READY:
{
  "ok": true,
  "status": "DEVICE_READY",
  "device_session": "opaque-token",
  "device": {"id": "...", "hardware_uuid": "...", "terminal_type": "kcs"},
  "next": "LOGIN"
}

Response ENROLLMENT_REQUIRED:
{
  "ok": true,
  "status": "ENROLLMENT_REQUIRED",
  "challenge_id": "...",
  "next": "ENROLL"
}
```

Token/session phải là opaque token; không đặt quyền hoặc thông tin nhạy cảm vào frontend state nếu backend vẫn chưa kiểm tra lại.

---

## 5. RFID whitelist và truy vết

### 5.1 Model nghiệp vụ đề xuất

Cần tách **RFID master/whitelist** khỏi **RFID usage history**:

- `t4.sqc.rfid.tag`: tag master, EPC normalized, status `active/revoked/blocked`, nguồn đăng ký, product/lot mapping nếu có.
- `t4.sqc.rfid.usage`: một lần tag được sử dụng, chứa tag, device, employee, plan, inspection, result, timestamp, direction/operation và outcome.
- `t4.sqc.rfid.event` (tùy nhu cầu): mọi lần scan, kể cả rejected/duplicate/unknown, để audit an ninh.

Không nên dùng `stock.lot` làm whitelist duy nhất. `stock.lot` biểu diễn serial/product trong inventory; RFID whitelist biểu diễn quyền tag được tham gia flow SQC. Hai record có thể liên kết nhưng không thay thế nhau.

### 5.2 Flow RFID target

```mermaid
sequenceDiagram
    participant Kiosk as t4_sqc_kios
    participant API as t4_sqc API
    participant Gateway as RFID Gateway
    participant DB as PostgreSQL

    Kiosk->>API: POST /api/v1/kiosk/rfid/scan
    API->>Gateway: Scan qua backend service
    Gateway-->>API: EPC
    API->>DB: Normalize + lookup RFID whitelist
    alt Tag không tồn tại/revoked/blocked
        API->>DB: Ghi rejected usage/event
        API-->>Kiosk: 403 RFID_NOT_ALLOWED
    else Tag hợp lệ
        API->>DB: Tạo usage record + trace_id
        API->>DB: Resolve product/lot/plan policy
        API-->>Kiosk: RFID_ACCEPTED + trace_id + inspection context
    end
```

### 5.3 Quy tắc whitelist RFID

- Normalize EPC ở backend, thống nhất uppercase/format trước khi lookup.
- Không cho kiosk tự quyết định tag hợp lệ bằng danh sách cache cục bộ.
- Không tự động đăng ký tag lạ trong production.
- Tag có thể dùng nhiều lần; mỗi lần phải tạo một usage/history record mới.
- Phải có idempotency key cho request scan/retry để không nhân đôi usage do network retry.
- Phải quyết định rõ policy cùng tag đang có inspection `in_progress`: từ chối, resume, hoặc tạo lượt mới có điều kiện.
- Mọi rejected tag cũng nên được audit, nhưng không được tạo inspection hợp lệ.
- Việc gắn RFID với product/lot phải được backend xác nhận; không tin product do kiosk gửi lên.

### 5.4 Hợp đồng API đề xuất

```text
POST /api/v1/kiosk/rfid/scan
Headers:
  Authorization: Bearer <device-session>
  Idempotency-Key: <unique-scan-request>
Request:
{
  "hardware_uuid": "HW-...",
  "direction": "start",
  "client_scan_id": "..."
}

Response accepted:
{
  "ok": true,
  "status": "RFID_ACCEPTED",
  "trace_id": "...",
  "tag": {"epc": "EPC...", "status": "active"},
  "product": {...},
  "inspection": {...}
}
```

---

## 6. API boundary giữa `t4_sqc` và `t4_sqc_kios`

### 6.1 Nhóm API backend cần có

| Nhóm | Ví dụ | Owner |
|---|---|---|
| Device attestation | `POST /api/v1/kiosk/devices/attest` | Backend policy/device integration |
| Enrollment | `POST /api/v1/kiosk/devices/enroll` | Backend policy |
| Device session | `POST /api/v1/kiosk/devices/heartbeat`, `POST .../logout` | Backend policy |
| Employee auth | `POST /api/v1/kiosk/auth/login`, `POST .../logout` | `t4_sqc` |
| Runtime context | `GET /api/v1/kiosk/context` | `t4_sqc` |
| RFID | `POST /api/v1/kiosk/rfid/scan` | `t4_sqc` + gateway adapter |
| Inspection | `POST /api/v1/kiosk/inspections`, `GET ...`, `POST .../checks` | `t4_sqc` |
| Phase/repair | `POST .../phases/{id}/finish`, `POST .../repair/complete` | `t4_sqc` |
| Result/history | `GET /api/v1/kiosk/history`, `GET .../results/{id}` | `t4_sqc` |

### 6.2 Quy tắc API

- Version hóa ngay từ đầu: `/api/v1/...`.
- Response có `ok`, `status/error_code`, `message`, `trace_id`.
- Không expose model name, database ID hoặc traceback như contract bắt buộc.
- API phải kiểm tra lại device session, employee session, device whitelist và RFID policy ở backend.
- Error code ổn định để frontend map sang UI; message có thể localized.
- API mutation cần idempotency cho enrollment, scan, answer, finish và finalize.
- Có timeout, correlation ID, audit log và rate limit ở endpoint public.
- Viết contract test độc lập để team device, backend và frontend phát triển song song.

### 6.3 Điều phải loại bỏ

- `t4_sqc_kios` gọi trực tiếp `request.env['t4.sqc...']` cho nghiệp vụ backend.
- Kiosk tự ghi `auth_code`, `backend_url` hoặc trạng thái whitelist vào database.
- Frontend dùng `device_uid` trên URL như bằng chứng duy nhất.
- Kiosk gọi RFID Gateway trực tiếp.
- Backend trả danh sách toàn bộ device/RFID whitelist xuống browser.
- Tự động tạo `stock.lot` hoặc RFID master khi tag chưa whitelist, trừ khi có policy explicit ở backend.

---

## 7. Thay đổi kiến trúc bắt buộc

### P0 — Bắt buộc trước khi chốt flow

1. **Chốt hardware identity contract:** tên field `hardware_uuid`, nguồn cấp, format, uniqueness, lifecycle và cách revoke.
2. **Chốt ownership với team device:** team nào tạo device registry, team nào tạo enrollment code, team nào quyết định whitelist.
3. **Tạo API v1 boundary:** backend expose endpoint; kiosk chỉ consume contract.
4. **Tách device attestation khỏi kiosk page:** không render runtime chỉ vì biết `device_uid` trong URL.
5. **Đưa device whitelist vào backend policy:** active/disabled/revoked/pending phải được kiểm tra server-side.
6. **Đưa RFID whitelist vào backend:** không bắt đầu inspection nếu tag không active trong whitelist.
7. **Tạo usage/audit history cho RFID:** mỗi lần scan accepted/rejected đều có traceability phù hợp.
8. **Bỏ direct model/service calls từ kiosk:** thay bằng HTTP API client riêng trong `t4_sqc_kios`.
9. **Định nghĩa session model:** device session và employee session phải tách; employee không thể đổi sang device khác.
10. **Thêm idempotency và correlation ID:** tránh duplicate inspection/usage khi kiosk retry.

### P1 — Bắt buộc trước pilot thiết bị thật

1. Thay route legacy `/api/kcs-kiosk/*` bằng hoặc bọc compatibility layer quanh `/api/v1/kiosk/*`.
2. Bỏ hoặc deprecate `/api/kcs-kiosk/setup/<device_uid>` kiểu ghi trực tiếp `auth_code`.
3. Chuyển password kiosk employee sang hash/constant-time verification.
4. Bảo vệ cookie/session bằng HTTPS, Secure, HttpOnly, SameSite phù hợp và rotation.
5. Thêm heartbeat/last_seen và revoke session từ backend.
6. Thêm màn hình riêng cho `DEVICE_NOT_ALLOWED`, `ENROLLMENT_REQUIRED`, `DEVICE_READY`, `RFID_NOT_ALLOWED`, `SESSION_EXPIRED`.
7. Thêm contract tests và integration tests cho mọi trạng thái whitelist.

### P2 — Bắt buộc trước production

1. Secure hardware attestation hoặc chữ ký thiết bị nếu yêu cầu chống giả UUID.
2. Rate limit và lockout cho enrollment/login/scan.
3. Audit dashboard cho device, RFID, employee, inspection và rejected events.
4. Backup/retention policy cho trace history.
5. Observability: API latency, reject count, duplicate/idempotency count, gateway health.
6. Version compatibility policy cho firmware, kiosk frontend và backend API.

---

## 8. Kế hoạch thay đổi code

### 8.1 Backend `t4_sqc`

- Tạo service/API layer riêng cho kiosk, không để controller frontend biết nội bộ model.
- Tạo device policy adapter để gọi module thiết bị của team khác.
- Bổ sung model/logic RFID whitelist, status, registration và usage history.
- Bổ sung endpoint attestation/enrollment/session/heartbeat.
- Bổ sung endpoint employee auth, context, RFID authorization, inspection và result.
- Chuẩn hóa error codes, response schema, idempotency và audit.
- Giữ API legacy trong thời gian chuyển tiếp nhưng đánh dấu deprecated và không thêm nghiệp vụ mới vào đó.

### 8.2 Frontend `t4_sqc_kios`

- Tạo bootstrap client: đọc hardware UUID từ runtime/device bridge và gọi attestation ngay khi mở default URL.
- Không tự quyết định whitelist; chỉ render trạng thái backend trả về.
- Tách state machine frontend:

```text
BOOT
  -> ATTESTING
  -> REJECTED
  -> ENROLLMENT_REQUIRED
  -> DEVICE_READY
  -> EMPLOYEE_LOGIN
  -> READY_TO_SCAN
  -> INSPECTION
  -> REPAIR_OR_RECHECK
  -> RESULT
  -> SESSION_EXPIRED / OFFLINE_ERROR
```

- Tạo API client tập trung, không rải `fetch`/URL hard-code trong component.
- Gửi `hardware_uuid`, device session, employee session và idempotency key theo contract.
- Xử lý retry có kiểm soát; không retry mù các mutation nếu thiếu idempotency key.
- Hiển thị rõ lý do từ chối nhưng không làm lộ policy/whitelist nội bộ.
- Không gọi RFID Gateway từ browser.

### 8.3 Module thiết bị của team khác

Cần thống nhất trước khi code:

- API/adapter trả device theo `hardware_uuid`.
- Trạng thái device: pending/active/disabled/revoked.
- Cách cấp và revoke enrollment code.
- Device có `terminal_type`, factory/line/capability nào.
- Heartbeat, last_seen, firmware/client version.
- Có hay không secure attestation/signature.
- Contract lỗi khi device không tồn tại hoặc không thuộc whitelist SQC.

---

## 9. Migration từ hiện trạng sang target

### Giai đoạn 0 — Contract và quyết định ownership

- Chốt từ điển dữ liệu: `hardware_uuid`, `device_id`, `device_uid`, `rfid_epc`, `trace_id`, `enrollment_code`.
- Chốt API OpenAPI/JSON schema và error codes.
- Chốt device module là source of truth nào; tránh hai module cùng tạo whitelist.

### Giai đoạn 1 — Backend policy trước

- Implement device attestation read-only.
- Implement RFID whitelist read-only/authorize.
- Implement audit records.
- Viết contract tests bằng các trạng thái allowed/unknown/disabled/revoked.

### Giai đoạn 2 — Kiosk bootstrap

- Frontend gửi hardware UUID lên default URL.
- Chuyển flow cũ `/sqc-kiosk/connect` sang state machine mới.
- Chỉ cho qua login khi device session hợp lệ.
- Giữ compatibility route tạm thời nếu cần rollout từng bước.

### Giai đoạn 3 — RFID và inspection

- Backend authorize tag trước khi tạo inspection.
- Tạo usage record/trace ID cho scan.
- Chuyển answer/finish/repair/finalize qua API v1.
- Test network retry và duplicate request.

### Giai đoạn 4 — Loại bỏ coupling cũ

- Xóa direct ORM/model calls từ `t4_sqc_kios`.
- Deprecate route `/api/kcs-kiosk/*` cũ sau thời gian chuyển tiếp.
- Xóa hoặc khóa setup ghi `auth_code` trực tiếp.
- Chỉ giữ legacy model/controller phục vụ migration dữ liệu khi còn cần.

---

## 10. Tiêu chí nghiệm thu

### Device whitelist

- UUID hợp lệ + active: được attestation và đi đến login.
- UUID không tồn tại: bị từ chối với `DEVICE_NOT_FOUND`.
- UUID disabled/revoked: bị từ chối với status tương ứng.
- UUID hợp lệ nhưng chưa setup: chỉ thấy enrollment screen.
- Enrollment code sai/hết hạn/đã dùng: không tạo session.
- Device session của thiết bị A không dùng được cho thiết bị B.

### RFID whitelist

- RFID active: được authorize và tạo usage trace.
- RFID unknown/revoked/blocked: không tạo inspection hợp lệ.
- Cùng RFID dùng lần hai: được phép nếu policy cho phép và tạo history record mới.
- Network retry cùng idempotency key: không tạo duplicate usage/inspection.
- RFID gắn sai product/lot: bị backend từ chối.
- Rejected tag vẫn được audit nhưng không trở thành result hợp lệ.

### Boundary module

- `t4_sqc_kios` không import model/service nội bộ của `t4_sqc` cho runtime nghiệp vụ.
- Có thể chạy contract test frontend với mock backend API.
- Có thể thay frontend mà không thay domain model.
- Có thể thay implementation device registry mà không sửa kiosk UI, nếu giữ API contract.
- Không có browser request trực tiếp đến PostgreSQL hoặc RFID Gateway.

### Vận hành

- Có log theo `trace_id`, `hardware_uuid` đã mask nếu cần, device, employee và EPC đã policy hóa.
- Có metric reject/accept, latency, gateway error và session expiry.
- Có cơ chế revoke device, revoke RFID và revoke session.

---

## 11. Các quyết định cần PM/team xác nhận

1. Tên chính thức của module kiosk: giữ `t4_sqc_kios` hay đổi thành `t4_sqc_kiosk`?
2. Hardware UUID do firmware cung cấp có chống giả hay chỉ là identifier?
3. Device whitelist thuộc module team thiết bị hay thuộc backend SQC?
4. Enrollment code được tạo bởi backend SQC, device module hay operator?
5. RFID whitelist map đến product/lot bắt buộc hay chỉ xác định tag hợp lệ?
6. Có cho phép cùng RFID có nhiều usage `in_progress` đồng thời không?
7. Khi tag đã dùng lại, policy là tạo inspection mới, resume inspection cũ hay chặn?
8. Device không có mạng lúc boot được phép offline login hay luôn phải online?
9. Thời hạn device session, enrollment code và RFID usage retention là bao lâu?
10. Thời gian duy trì compatibility với các route `/api/kcs-kiosk/*` hiện tại là bao lâu?

---

## 12. Kết luận

Hướng target là **backend-first, API-first và whitelist-first**:

- Thiết bị boot vào default URL và cung cấp hardware UUID.
- Backend là nguồn sự thật duy nhất cho device whitelist và RFID whitelist.
- Kiosk chỉ là frontend/client, không tự xác thực whitelist và không gọi model trực tiếp.
- `t4_sqc` quản lý domain, policy, audit, RFID traceability và API.
- `t4_sqc_kios` quản lý UI/state/client API.
- Module thiết bị của team khác cung cấp device registry/identity qua adapter hoặc API contract.
- Mọi inspection phải bắt đầu từ device session hợp lệ và RFID whitelist hợp lệ.

Đây là thay đổi kiến trúc bắt buộc để bảo đảm thiết bị lạ và RFID lạ bị chặn ở backend, đồng thời giữ được khả năng truy vết lâu dài cho từng lần sử dụng tag.
