# SQC / KCS Kiosk — Kiến trúc hệ thống

> **Trạng thái tài liệu:** cập nhật ngày 2026-10-02 theo source hiện tại trong workspace và commit `148eefb` (`origin/test`) của addon `t4_sqc`.
>
> **Phạm vi:** hai custom addon Odoo 19 (`t4_sqc`, `t4_sqc_kios`), stack Docker Compose local, luồng KCS/Kiosk và tích hợp RFID Gateway.

## 1. Tổng quan

Hệ thống SQC quản lý kế hoạch kiểm tra chất lượng, checklist theo tài liệu/công đoạn, kết quả kiểm tra và luồng sửa chữa/recheck trong Odoo.

- **`t4_sqc`** là domain layer: defect, severity, category, document, plan, phase, inspection, result và các API SQC legacy.
- **`t4_sqc_kios`** là runtime layer: thiết bị kiosk mới, enrollment terminal, frontend kiosk hard-coded, session nhân viên, RFID và repair/recheck.
- **Odoo 19** là application server và lớp ORM/API.
- **PostgreSQL 16** là database.
- **RFID Gateway** là service HTTP bên ngoài Odoo; gateway có thể là reader thật hoặc virtual simulator.

```mermaid
flowchart LR
    Browser[Tablet / Browser Kiosk]
    Admin[Odoo Backend]
    Odoo[Odoo 19\n`t4_sqc` + `t4_sqc_kios`]
    DB[(PostgreSQL 16)]
    Gateway[FastAPI RFID Gateway\nreal hoặc virtual]
    Reader[UHF RFID Reader]

    Browser -->|HTTP / JSON| Odoo
    Admin -->|Odoo Web UI| Odoo
    Odoo -->|ORM| DB
    Odoo -->|HTTP scan/read| Gateway
    Gateway --> Reader
```

## 2. Phiên bản và triển khai local

### 2.1 Addon hiện tại

| Addon | Version manifest | Dependencies chính | Vai trò |
|---|---:|---|---|
| `t4_sqc` | `19.0.1.7.0` | `base`, `mail`, `product`, `mrp`, `stock`, `hr` | Domain KCS và API core/legacy |
| `t4_sqc_kios` | `19.0.1.5.5` | `base`, `web`, `website`, `t4_sqc`, `hr`, `stock` | Kiosk runtime và terminal |

Hai addon đều `installable` và `application`. UI kiosk được viết trực tiếp bằng JavaScript/XML/SCSS; không phụ thuộc Screen Builder.

### 2.2 Docker Compose

```mermaid
graph TB
    subgraph Host[Linux Host]
        subgraph Compose[Docker Compose]
            Odoo[container `sqc_odoo`\nimage `odoo:19.0`\nport 8069 / 8072]
            DB[container `sqc_db`\nimage `postgres:16`]
            OVol[(odoo_data)]
            DBVol[(postgres_data)]
        end
        Addons[./addons -> /mnt/extra-addons]
        Config[./config/odoo.conf -> /etc/odoo/odoo.conf:ro]
    end

    Browser[Browser] --> Odoo
    Odoo --> DB
    Addons --> Odoo
    Config --> Odoo
    Odoo --> OVol
    DB --> DBVol
```

Thông tin local:

- Odoo: `http://localhost:8069`; longpolling: `8072`.
- PostgreSQL service: `db`; Odoo kết nối database bằng host `db`.
- Addons được mount từ `./addons` vào `/mnt/extra-addons`.
- Config được mount read-only từ `config/odoo.conf`.
- RFID hardware gateway mặc định: `http://127.0.0.1:8090`.
- RFID virtual simulator dùng trong demo/test: `http://127.0.0.1:8091`.

## 3. Các lớp ứng dụng

```mermaid
flowchart TB
    subgraph UI[Presentation]
        Backend[Backend XML views]
        Kiosk[Owl kiosk app\nJS + XML + SCSS]
        Launcher[Backend kiosk launcher]
    end
    subgraph API[HTTP / API]
        Terminal[Terminal connect controller]
        Runtime[Kiosk runtime controller]
        Legacy[Core SQC JSON-RPC controllers]
    end
    subgraph Services[Runtime services]
        Context[SqcKioskContextService]
        TerminalSvc[SqcKioskTerminalService]
        RFID[SqcRfidGatewayService]
        UHF[UHF gateway adapter]
    end
    subgraph Domain[Odoo models]
        Core[Plan / Document / Phase / Inspection / Result]
        Device[Device / Enrollment / RepairTask]
        OdooModels[Product / Lot / HR / MRP]
    end
    DB[(PostgreSQL)]
    External[RFID Gateway / Reader]

    UI --> API
    Terminal --> TerminalSvc
    Runtime --> Context
    Runtime --> RFID
    Legacy --> Core
    Services --> Domain
    RFID --> External
    Domain --> DB
```

`t4_sqc` chứa business logic chủ yếu trong model và controller. `t4_sqc_kios` đóng gói các service runtime để controller và frontend không truy cập database trực tiếp.

## 4. Ranh giới module và controller

### 4.1 `t4_sqc`

Các model domain chính:

- `sqc.defect.category`, `sqc.defect.type`, `sqc.defect.severity`.
- `t4.sqc.document`, `t4.sqc.document.line`, `t4.sqc.document.phase`.
- `t4.sqc.plan`, `t4.sqc.phase`, `t4.sqc.config`.
- `t4.sqc.inspection`, `t4.sqc.inspection.phase`, `t4.sqc.inspection.check`.
- `t4.sqc.result`, `t4.sqc.result.defect`.
- Extension cho `stock.lot` và `product.sku`.

Các controller được import trong `controllers/__init__.py`:

- `sqc_base_controller`: decorator và tiện ích API.
- `sqc_config_controller`: `/api/sqc/config`.
- `sqc_inspection_controller`: scan/get/cancel inspection.
- `sqc_check_controller`: trả lời check và ghi defect.
- `sqc_phase_controller`: thao tác phase/check/repair.

File `t4_sqc/controllers/sqc_kiosk_controller.py` vẫn tồn tại nhưng **không được import**, vì vậy route kiosk cũ của module này không đăng ký trong runtime.

### 4.2 `t4_sqc_kios`

Model runtime:

- `t4.sqc.kiosk.device`: kiosk mới, `device_uid`, `terminal_type`, `pairing_state`, `setup_state`, gateway URL và terminal token hash.
- `t4.sqc.kiosk.enrollment.code`: mã enrollment một lần, lưu hash và thời hạn.
- `t4.sqc.repair.task`: theo dõi xử lý repair.

Controller đang hoạt động:

- `sqc_kiosk_controller.py`: render `/kcs-kiosk/<device_uid>` và các API `/api/kcs-kiosk/*`.
- `terminal_connect_controller.py`: connect/enrollment `/sqc-kiosk/*` và `/api/sqc-kiosk/*`.

Frontend:

- `static/src/kiosk/`: `kcs_kiosk_app.js`, XML template, SCSS và `terminal_connect.js`.
- `static/src/launcher/`: launcher trong backend bằng JS/XML/SCSS.

### 4.3 Legacy và migration

`t4.sqc.kiosk` và `t4.sqc.kiosk.employee` trong `t4_sqc/models/qsc_kiosk.py` vẫn được giữ để tương thích dữ liệu/migration và một số dữ liệu demo cũ. Runtime kiosk mới sử dụng `t4.sqc.kiosk.device` và flow enrollment/token của `t4_sqc_kios`.

Migration `19.0.1.2.0` đã loại bỏ trường Screen Builder `display_id`; kiến trúc hiện tại không còn dựa trên Screen Builder.

```text
t4_sqc_kios -> t4_sqc
t4_sqc      -> không phụ thuộc t4_sqc_kios
Browser     -> không truy cập PostgreSQL trực tiếp
Reader      -> giao tiếp qua RFID Gateway, không gọi Odoo trực tiếp
```

## 5. Domain và quan hệ dữ liệu

```mermaid
erDiagram
    PRODUCT_TEMPLATE ||--o{ PRODUCT_PRODUCT : has
    PRODUCT_PRODUCT ||--o{ STOCK_LOT : identified_by
    PRODUCT_TEMPLATE ||--o{ T4_SQC_DOCUMENT : defines
    T4_SQC_DOCUMENT ||--o{ T4_SQC_DOCUMENT_LINE : contains
    T4_SQC_DOCUMENT ||--o{ T4_SQC_DOCUMENT_PHASE : configures
    T4_SQC_PHASE ||--o{ T4_SQC_DOCUMENT_PHASE : uses
    SQC_DEFECT_CATEGORY ||--o{ SQC_DEFECT_TYPE : groups
    SQC_DEFECT_SEVERITY ||--o{ SQC_DEFECT_TYPE : rates
    SQC_DEFECT_TYPE ||--o{ T4_SQC_DOCUMENT_LINE : checks
    T4_SQC_PLAN }o--|| PRODUCT_TEMPLATE : targets
    T4_SQC_PLAN }o--o| PRODUCT_PRODUCT : variant
    T4_SQC_PLAN }o--o| T4_SQC_DOCUMENT : uses
    T4_SQC_PLAN ||--o{ T4_SQC_INSPECTION : starts
    T4_SQC_INSPECTION ||--o{ T4_SQC_INSPECTION_PHASE : contains
    T4_SQC_INSPECTION_PHASE ||--o{ T4_SQC_INSPECTION_CHECK : contains
    T4_SQC_RESULT ||--o{ T4_SQC_RESULT_DEFECT : snapshots
    T4_SQC_KIOSK_DEVICE }o--o| T4_SQC_PLAN : resolves
    T4_SQC_KIOSK_ENROLLMENT_CODE }o--o| T4_SQC_KIOSK_DEVICE : enrolls
    T4_SQC_REPAIR_TASK }o--|| T4_SQC_INSPECTION : handles
```

Context runtime được resolve theo chuỗi:

```text
terminal token / device_uid
  -> kiosk device
  -> KCS plan đang hiệu lực
  -> product / variant
  -> KCS document
  -> document phase và lines
  -> inspection / checks
  -> result / result defects
```

RFID là identity của serial trong `stock.lot`. Khi chưa có lot, flow có thể tạo hoặc resolve lot theo product của plan; nếu RFID đã gắn với product khác thì flow phải chặn để tránh sai sản phẩm.

## 6. Enrollment, session và readiness

Thiết bị mới tách riêng identity, pairing và setup:

- Browser giữ cookie `sqc_terminal_token`; database chỉ giữ `terminal_token_hash`.
- `pairing_state`: `unconfigured`, `ready`, `disabled`.
- `setup_state`: `pending`, `connected`, `failed`.
- Enrollment code được sinh một lần, lưu SHA-256, có expiry và được consume một lần.
- Terminal service cập nhật `paired_at`, `last_seen`, browser info và operator gần nhất.

```mermaid
sequenceDiagram
    actor Operator as Người setup
    participant Browser
    participant Odoo
    participant DB as PostgreSQL
    participant Admin as Backend Admin

    Browser->>Odoo: GET /sqc-kiosk
    Odoo-->>Browser: /sqc-kiosk/connect nếu chưa có token
    Operator->>Admin: Lấy enrollment code
    Operator->>Browser: Nhập code
    Browser->>Odoo: POST /api/sqc-kiosk/enroll
    Odoo->>DB: Hash + consume code
    Odoo->>DB: Ghép device + lưu token hash
    Odoo-->>Browser: Set-Cookie sqc_terminal_token
    Browser->>Odoo: GET /sqc-kiosk
    alt pairing_state = ready
        Odoo-->>Browser: Redirect runtime kiosk
    else unconfigured hoặc disabled
        Odoo-->>Browser: Waiting/configuration hoặc disabled
    end
```

## 7. Luồng KCS và repair/recheck

```mermaid
sequenceDiagram
    actor Employee as Nhân viên KCS
    participant UI as Kiosk Owl app
    participant API as Kiosk controller
    participant Context as Context service
    participant Gateway as RFID Gateway
    participant DB as Odoo ORM

    Employee->>UI: Mở kiosk và đăng nhập
    UI->>API: context + login
    API->>Context: Resolve device/plan/product/document
    Context->>DB: Tạo hoặc mở inspection
    Employee->>UI: Scan RFID
    UI->>API: RFID request
    API->>Gateway: POST /scan hoặc GET /read/epc
    Gateway-->>API: EPC
    API->>DB: Resolve lot và mở checklist
    loop Mỗi check
        Employee->>UI: PASS/FAIL, note, image, location
        UI->>API: Answer check
        API->>DB: Lưu inspection check
    end
    Employee->>UI: Finish phase
    API->>DB: Done hoặc repair
    alt Có lỗi FAIL
        Employee->>UI: Complete repair
        API->>DB: Tạo round recheck theo scope
    else Không có lỗi
        API->>DB: Mở phase kế tiếp hoặc finalize
    end
    Employee->>UI: Scan/finish lần cuối
    API->>DB: Tạo result snapshot
```

Trạng thái chính:

```text
Inspection:       in_progress -> done | cancel
Inspection phase:  pending -> checking -> done
                                      \-> repair -> recheck -> done
```

Các check còn `pending` khi finish phase được xử lý theo business rule hiện tại. Check FAIL có thể yêu cầu image, location hoặc note tùy system parameter. `t4_sqc.recheck_scope = failed_only` giới hạn recheck vào các check FAIL của round trước.

## 8. Route map

### Terminal/connect (`t4_sqc_kios`)

| Route | Mục đích |
|---|---|
| `/sqc-kiosk` | Entrypoint, nhận diện cookie và điều hướng |
| `/sqc-kiosk/connect` | Trang nhập enrollment code |
| `/api/sqc-kiosk/enroll` | Consume code, pair terminal, set cookie |
| `/api/sqc-kiosk/context` | Context của terminal đã enroll/ready |

### Kiosk runtime (`t4_sqc_kios`)

| Route | Mục đích |
|---|---|
| `/kcs-kiosk/<device_uid>` | Render hard-coded kiosk |
| `/api/kcs-kiosk/context/<device_uid>` | Runtime context |
| `/api/kcs-kiosk/setup/<device_uid>` | Setup state |
| `/api/kcs-kiosk/login/<device_uid>` | Login nhân viên kiosk |
| `/api/kcs-kiosk/logout/<device_uid>` | Logout |
| `/api/kcs-kiosk/rfid/<device_uid>` | Scan/start/finalize flow |
| `/api/kcs-kiosk/rfid/scan/<device_uid>` | Gọi gateway để scan trực tiếp |
| `/api/kcs-kiosk/check/<check_id>` | Ghi PASS/FAIL |
| `/api/kcs-kiosk/finish/<inspection_id>` | Finish phase/inspection |
| `/api/kcs-kiosk/repair/<inspection_id>/complete` | Hoàn tất repair, chuyển recheck |
| `/api/kcs-kiosk/state/<device_uid>` | Khôi phục state |
| `/api/kcs-kiosk/history/<device_uid>` | Lịch sử |
| `/api/kcs-kiosk/document-image/<device_uid>` | Hình ảnh tài liệu |

### Core/legacy (`t4_sqc`)

Các route `/api/sqc/config`, `/api/sqc/inspection/*`, `/api/sqc/check/*` và `/api/sqc/phase/*` phục vụ API core/legacy với JSON-RPC và auth backend. Controller kiosk cũ trong `t4_sqc` không được import nên không cạnh tranh với route runtime mới.

## 9. RFID Gateway

`SqcRfidGatewayService` chọn gateway theo `rfid_gateway_url` trên device, sau đó fallback theo API mà gateway hỗ trợ:

1. Hardware gateway: `POST /scan`, trả `epc`, antenna và RSSI.
2. Virtual gateway: nếu `/scan` trả 404, chuyển sang `POST /mode/answer` rồi `GET /read/epc`; EPC lấy từ trường `hex`.
3. Nếu inventory đang chạy và trả 409, service dừng inventory rồi retry một lần.

Browser chỉ gọi Odoo. Odoo gọi gateway bằng HTTP; gateway mới giao tiếp với reader thật hoặc simulator. Timeout scan được giới hạn trong service và lỗi kết nối được chuyển thành lỗi nghiệp vụ cho kiosk.

## 10. Security và dữ liệu nhạy cảm

Đã có:

- Hash enrollment code và terminal token.
- Enrollment expiry/single-use.
- Cookie terminal HTTP-only, SameSite Lax; Secure khi chạy HTTPS.
- Session server-side cho device, employee, inspection và RFID.
- ACL/group riêng cho SQC và KCS Kiosk Manager.
- Browser không có quyền truy cập trực tiếp database.

Các điểm cần harden trước production:

1. Mật khẩu `t4.sqc.kiosk.employee` vẫn cần được chuyển khỏi plaintext sang hash và constant-time verification.
2. `auth_code` trên device là legacy field; cần hash, loại bỏ hoặc thay thế hoàn toàn bằng enrollment/token.
3. Cần thống nhất policy cho route public `/kcs-kiosk/<device_uid>` và buộc terminal token nếu UUID không đủ để xác thực terminal.
4. Bật HTTPS/reverse proxy, rate limit login/enrollment, audit thất bại và secret rotation.
5. Không dùng credential/demo RFID trong production.

## 11. Cấu hình nghiệp vụ và demo

System parameters được seed bởi `t4_sqc/data/sqc_system_param.xml`:

| Key | Giá trị demo | Ý nghĩa |
|---|---:|---|
| `t4_sqc.recheck_scope` | `failed_only` | Phạm vi recheck |
| `t4_sqc.fail_require_image` | `False` | FAIL có cần ảnh |
| `t4_sqc.fail_require_location` | `False` | FAIL có cần vị trí |
| `t4_sqc.fail_require_note` | `False` | FAIL có cần note |
| `t4_sqc.max_image_size_mb` | `5` | Kích thước ảnh tối đa |
| `t4_sqc_kios.rfid_gateway_url` | fallback `8090` | Gateway mặc định |

Demo kiosk trong `t4_sqc_kios/data/sqc_kiosk_demo_data.xml` dùng:

- Device UID: `SQC-DEMO-KIOSK-001`.
- Employee code: `DEMO-KCS-001`.
- Password demo: `demo123`.
- Gateway simulator: `http://127.0.0.1:8091`.
- RFID demo: `EPC-DEMO-0001` đến `EPC-DEMO-0004`.

Demo credential chỉ dành cho local/test và phải được thay đổi trước production.

## 12. Cấu trúc thư mục

```text
/home/rat/sqc
├── addons/
│   ├── t4_sqc/
│   │   ├── models/          # Domain, product SKU và legacy kiosk models
│   │   ├── controllers/     # Core/legacy SQC APIs
│   │   ├── views/           # Backend/QWeb views
│   │   ├── data/            # Sequence và system parameters
│   │   ├── security/        # Groups và ACL core
│   │   ├── report/          # QWeb reports
│   │   └── static/          # Backend fields/list views và legacy assets
│   └── t4_sqc_kios/
│       ├── models/          # Device, enrollment, repair task
│       ├── controllers/     # Terminal và kiosk runtime APIs
│       ├── services/        # Context, terminal, RFID, UHF
│       ├── wizard/          # Terminal enrollment wizard
│       ├── views/           # Device, launcher và kiosk templates
│       ├── data/            # Kiosk demo data
│       ├── security/        # Kiosk groups và ACL
│       └── static/          # Kiosk app và backend launcher
├── config/odoo.conf
├── docker-compose.yml
├── .env.example
├── README.md
└── arch.md
```

## 13. Roadmap

### P0 — Production readiness

1. Hash kiosk employee password và xử lý `auth_code` legacy.
2. Bảo vệ nhất quán direct kiosk route bằng terminal token.
3. HTTPS, reverse proxy, secret management, rate limit và audit.
4. Unit/integration/e2e test cho enrollment, login, RFID, finish, repair/recheck và idempotent finalize.

### P1 — Vận hành

1. Đóng gói RFID Gateway thành service/container có health check.
2. Retry/timeout/circuit breaker và quan sát gateway.
3. Backup PostgreSQL, log aggregation và CI build/migration/smoke test.

### P2 — Mở rộng nghiệp vụ

1. Workflow Repair Task cho thợ sửa và supervisor.
2. Xử lý nhiều RFID/nhiễu scan và chính sách concurrency.
3. Dashboard defect rate, severity, recheck rate và thời gian xử lý.
4. Chuẩn hóa/deprecate các API legacy.

## 14. Kết luận

Source hiện tại có vertical slice local/demo hoàn chỉnh: terminal enrollment, kiosk runtime, login nhân viên, RFID-to-lot, inspection nhiều phase, checklist PASS/FAIL, repair/recheck và result snapshot.

Điểm kiến trúc quan trọng nhất là module `t4_sqc_kios` đã thay thế **runtime** kiosk cũ bằng `t4.sqc.kiosk.device` và token enrollment, trong khi các model/controller legacy vẫn được giữ có chủ đích để tương thích dữ liệu hoặc API cũ. Vì vậy khi phát triển mới cần đặt UI/terminal flow trong `t4_sqc_kios`, còn domain và dữ liệu KCS vẫn thuộc `t4_sqc`.
