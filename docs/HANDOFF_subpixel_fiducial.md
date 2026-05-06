# Sub-pixel 피듀셜 정밀도 작업 인계 문서

작업일: 2026-05-04
브랜치: `edit_01`
관련 사용자 의도: F1/F2 피듀셜 마크 위치를 sub-pixel(소수점)로 측정하고, 허용오차(1px / 0.1px 등)를 설정 가능하게 만들기. 정밀 기계에서 작은 검출 오차가 위험하므로 정확도와 허용오차 관리가 핵심.

---

## 1. 결정된 설계

### 자료형 흐름
| 레이어 | 이전 | 변경 후 |
|---|---|---|
| YOLO 출력 (`box.xywh`) | float (이미) | float (캐스트 손실 제거) |
| Edge `BoundingBox` (x/y/w/h) | int | **int 유지** (DB·렌더 호환) |
| Edge `DetectionItem.center_xf/yf` | — | **신설 Optional[float]** |
| Edge `InspectionPacket.fiducial1/2_x/y` | Optional[int] | **Optional[float]** |
| HTTP JSON | integer | number(소수) |
| Java DTO `InspectionRequestDto`/`InspectionResponseDto` | `Integer` | **`Double`** |
| Java Entity `InspectionLog` | `Integer` | **`Double`** |
| MySQL 컬럼 `fiducial1_x/...` | `INT` | **`DOUBLE`** (수동 ALTER) |
| TypeScript | `number \| null` | `number \| null` (변경 없음) |
| 화면 표시 | 정수 | `.toFixed(3)` |

### 핵심 원칙 (사용자 지시)
> 형변환이 이뤄지면 **원래 자료형이 무엇이었는지 확인하고** 수정해야 함.

→ YOLO 원본은 float이었으나 `int(cx - bw/2)`에서 손실되던 것을 발견 → 보존하도록 수정.

---

## 2. 변경된 파일 (총 11개)

### Edge (Python)
- `edge/models/schemas.py`
  - `DetectionItem`에 `center_xf: Optional[float]`, `center_yf: Optional[float]` 추가
  - `center_xf_or_bbox()` / `center_yf_or_bbox()` 헬퍼 추가 (저장된 float 우선, 없으면 bbox 기반 float)
  - `center_x` / `center_y` 정수 property는 **하위 호환 유지**
  - `InspectionPacket.fiducial1/2_x/y` 타입 → `Optional[float]`
- `edge/inference/yolo_detector.py` — `DetectionItem` 생성 시 `center_xf/yf=float(cx)/float(cy)` 저장
- `edge/inference/alignment.py`
  - `compute_alignment` arctan2를 sub-pixel float 입력으로 계산
  - 로그 형식 `%.3f`/`%.6f`, `angle_error_deg` round(6)
  - `deskew_image_by_fiducial_angle` / `align_image_to_reference_by_fiducials`에서 affine 변환 후 sub-pixel 중심 보존
- `edge/config/settings.py`
  - `FIDUCIAL_POSITION_TOLERANCE_PX: float = 1.0` (허용오차)
  - `FIDUCIAL_POSITION_DECIMALS: int = 3` (표시 자릿수)
- `edge/main.py`
  - `import math` 추가
  - 정합 직후 F1·F2 잔차 계산·로깅·tolerance 초과 경고
  - 패킷에 `center_xf_or_bbox()`로 sub-pixel 좌표 전달

### Edge — 신규 평가 도구
- `edge/tools/eval_fiducial_position.py` — val 셋의 GT 라벨 vs 검출 중심 거리 통계(mean/median/p95/max) + 허용오차 구간별 통과율(%) + per-image CSV

### Backend (Java)
- `backend/src/main/java/com/inspection/dto/InspectionRequestDto.java` — `Integer → Double` (4개)
- `backend/src/main/java/com/inspection/dto/InspectionResponseDto.java` — `Integer → Double` (4개)
- `backend/src/main/java/com/inspection/domain/entity/InspectionLog.java` — `Integer → Double` (4개)
- (`InspectionService.java`는 Lombok 빌더 자동 갱신으로 코드 변경 불필요)

### DB 마이그레이션 (신규)
- `backend/src/main/resources/db/V1__fiducial_columns_to_double.sql` — `ALTER TABLE inspection_log MODIFY COLUMN fiducial1_x/y, fiducial2_x/y DOUBLE NULL`

### Frontend (TypeScript)
- `frontend/src/components/inspection/InspectionTable.tsx` — `fmtCoord(v) = v.toFixed(3)` (FIDUCIAL_DECIMALS=3)
- `frontend/src/components/inspection/DefectViewer.tsx` — F1/F2 중심 표시 `.toFixed(3)` (SVG 렌더링은 float 그대로 사용)

---

## 3. 검증 완료 항목

- Python `py_compile` (8개 파일) 통과
- 파일 인코딩 UTF-8, 한글 무결성 정상
- Java 정적 타입 트레이스: DTO/Entity/Service 호출부 8건 모두 `Double` 일치
- TypeScript 변경: `number.toFixed()` 표준 메서드 사용 (타입 안전)

## 4. 사용자 환경에서 검증 미완료 (남은 일)

| 항목 | 명령 | 비고 |
|---|---|---|
| Java 컴파일 | `cd backend && mvn compile` | JDK 17 + Maven 필요 |
| TypeScript 검사 | `cd frontend && npm install && npx tsc --noEmit` | node_modules 부재 |
| DB 마이그레이션 | `mysql -u root -p inspection_db < backend/src/main/resources/db/V1__fiducial_columns_to_double.sql` | **반드시 적용 필요** |
| 통합 런타임 테스트 | edge·backend·frontend 기동 후 실제 검사 1회 | sub-pixel 좌표가 DB·UI에 정상 반영되는지 |
| Eval 도구 실행 | `python edge/tools/eval_fiducial_position.py --model weights/best.pt --data-yaml dataset/data.yaml --fiducial-class 2 --tolerance 0.1 0.5 1.0` | val 셋 위치 정확도 통계 |

---

## 5. 잔존 위험·주의사항

- **DB 마이그레이션 미적용 시**: 기존 `INT` 컬럼에 float 값 저장 → MySQL이 자동 절삭 → sub-pixel 의미 상실. 마이그레이션이 핵심 게이트.
- **`ddl-auto: validate`로 전환 시**: 마이그레이션 먼저 적용 후 재기동해야 검증 통과.
- **기존 INT 데이터**: `ALTER ... DOUBLE`은 widening 변환이라 무손실.
- **F1 score는 별도 작업**: 사용자가 옵션 B(위치 정밀도)만 선택. F1 score 계산은 향후 작업.

---

## 6. 사용자 결정 메모

- **F1 = 피듀셜 마크 1번** (F1 score가 아님)
- 사용자가 옵션 B (sub-pixel 위치 + 허용오차) 선택, 옵션 A(F1 score)는 보조 지표로만 인지
- 백엔드까지 sub-pixel 전달 결정 → DTO/Entity/DB 모두 변경
- 자료형 변환 시 **원본 타입 추적 후 일관 변경** 원칙 적용

---

## 7. 다음 세션에서 이어서 할 만한 작업

1. **사용자 환경 빌드 결과 회수** → 컴파일 에러나 마이그레이션 이슈 디버깅
2. **F1 score 계산** (옵션 A): `eval_fiducial_models.py`에 F1 = 2PR/(P+R) 컬럼 추가, 자릿수 옵션화
3. **runtime tolerance를 FAIL 기준으로 격상**: 현재는 경고만 — `ALIGN_TOLERANCE_FAIL_ENABLED` 같은 플래그로 FAIL 판정 옵션 추가
4. **Frontend SVG 표시 검증**: sub-pixel 좌표가 캔버스/SVG 렌더링에서 의도대로 보이는지
5. **InspectionPacket의 angle_error_deg 정밀도**: 현재 round(6) 적용했으나 백엔드 `Float`(32-bit)이라 일부 정밀도 손실 — `Double`로 격상 검토

---

## 8. 작업 재개 시 빠른 컨텍스트 복구 명령

```bash
# 변경된 파일 목록 확인
git status

# 핵심 변경 파일 diff
git diff edge/models/schemas.py
git diff edge/inference/alignment.py
git diff backend/src/main/java/com/inspection/domain/entity/InspectionLog.java

# 신규 파일 확인
ls edge/tools/eval_fiducial_position.py
ls backend/src/main/resources/db/V1__fiducial_columns_to_double.sql

# 이 인계 문서 위치
cat docs/HANDOFF_subpixel_fiducial.md
```

---

## 9. PFF02–PFF07 진행 로그 (2026-05-06, 브랜치 `edit_02`)

§7 "다음 세션 후보 작업"이 모두 완료되었고, 부수 발견 1건도 함께 정리됨. 본 절은 PFF01 스냅샷(§1–§7)을 갱신하지 않고, 그 위에 누적된 변경만 기록한다.

### 9.1 커밋 체인

| Commit | Tag | 요지 |
|---|---|---|
| `2b59ffe` | PFF02 | `ALIGN_TOLERANCE_FAIL_ENABLED` 플래그 도입. True일 때 정합 잔차가 `FIDUCIAL_POSITION_TOLERANCE_PX` 초과 시 synthetic `ALIGN_TOLERANCE_EXCEEDED:F1=...,F2=...,tol=...` DefectPayload 추가 + `final_result=FAIL` (expected_counts 누락과 동일 패턴). DTO/Entity/DB 무변경. 기본 False(하위 호환). |
| `0ac66bf` | PFF03 | `edge/.env.example`에 sub-pixel 관련 키 3개(`FIDUCIAL_POSITION_TOLERANCE_PX`, `FIDUCIAL_POSITION_DECIMALS`, `ALIGN_TOLERANCE_FAIL_ENABLED`) 누락 보강. |
| `af80ef6` | PFF04 | `edge/tools/eval_fiducial_models.py`에 F1 score 컬럼 추가 (`2*P*R/(P+R)`, P+R=0 가드, 위치는 R 다음). `--decimals` CLI 인자(default 4) 도입 — 기존 하드코딩된 `round(.,4)`/`:.4f`를 모두 변수화. 정렬 키와 운영 detect_success 우선 정책은 surgical하게 유지. |
| `f5e5b35` | PFF05 | `frontend/src/components/inspection/DefectViewer.tsx` SVG 안 피듀셜 좌표 텍스트를 `Math.round(x), Math.round(y)` → `x.toFixed(3), y.toFixed(3)` 로 통일 (테이블·메타패널과 정합). 배경 박스 폭 176→220px (텍스트 길이 수용). |
| `d12c0d8` | PFF06 | `angle_error_deg` `Float`(32-bit) → `Double`(64-bit) 격상. Entity·RequestDto·ResponseDto 3파일 + `V2__angle_error_deg_to_double.sql` 신규. Edge Python(이미 64-bit) / Frontend(JS Number 64-bit) / 화면 `.toFixed(2)` 모두 변경 불필요. |
| `f9cdc4d` | PFF07 | `DefectViewer.tsx` 필터 확장: `ALIGN_TOLERANCE_EXCEEDED:` 접두어도 `MISSING:`처럼 reason-only로 분류 → SVG `overlayDefects`에서 빠지고 "FAIL 원인" 패널로 이동. `isReasonOnly` 헬퍼로 정리. |

### 9.2 신규 파일

- `backend/src/main/resources/db/V2__angle_error_deg_to_double.sql` — `ALTER ... DOUBLE NULL`. 데이터 손실 없음(widening). DB가 fresh일 경우 `ddl-auto=update`가 처음부터 DOUBLE로 만들어주므로 적용 불필요.

### 9.3 자료형 흐름 갱신 (§1 표 보강)

| 레이어 | 컬럼 | 이전 | PFF06 이후 |
|---|---|---|---|
| Java DTO `InspectionRequestDto`/`InspectionResponseDto` | `angleErrorDeg` | `Float` | **`Double`** |
| Java Entity `InspectionLog` | `angleErrorDeg` | `Float` | **`Double`** |
| MySQL 컬럼 `angle_error_deg` | `FLOAT` | **`DOUBLE`** (V2 ALTER, 또는 fresh DB는 ddl-auto에서 자동 생성) |

피듀셜 좌표 4컬럼(PFF01)·angle 1컬럼(PFF06) 모두 64-bit double로 통일.

### 9.4 사용자 환경 검증 결과 (§4 갱신)

| 항목 | 상태 |
|---|---|
| `cd backend && mvn compile` (PFF02 직후) | ✅ BUILD SUCCESS, 12 sources |
| `cd backend && mvn clean compile` (PFF06 직후, full rebuild) | ✅ BUILD SUCCESS, 12 sources. Lombok이 Float→Double에 맞춰 getter/Builder 자동 갱신 |
| Python `py_compile` (수정된 모든 파일) | ✅ 통과 |
| DB 스키마 `inspection_log.fiducial1/2_x/y` | ✅ `DOUBLE` 확인 (fresh DB → ddl-auto가 PFF01 엔티티 기준으로 생성) |
| DB V2 마이그레이션(`angle_error_deg`) | 🟡 fresh DB라면 자동 생성. 데이터가 있는 환경이면 적용 필요 |
| TypeScript `npx tsc --noEmit` | ❌ 미실행 (frontend `node_modules` 부재) |
| 런타임 스모크 테스트 (`ALIGN_TOLERANCE_FAIL_ENABLED=true` + PCB 살짝 틀기) | ❌ 보류 — PC에는 카메라/PCB 없어 더미 모드로 빠짐. 라즈베리파이에서 진행 필요 |
| Eval 도구 `--decimals` 옵션 실행 검증 | ❌ 미실행 |

### 9.5 스모크 테스트 사전 점검 (다음 세션용 메모)

권장 경로: **edge만 라즈베리파이, backend·frontend는 PC**. edge `.env`의 `SERVER_BASE_URL=http://<PC IP>:8080`.

| 사전 의존성 | 명령 |
|---|---|
| edge Python deps | `cd edge && pip install -r requirements.txt` |
| frontend node deps | `cd frontend && npm install` |
| backend 8080 점유 정리 | `pkill -f spring-boot && lsof -i :8080` (WSL 안) |

PC만으로 합성 검증 필요 시: `create_dummy_packet()`에 일회성 디버그 패치를 끼워 넣어 `ALIGN_TOLERANCE_EXCEEDED` synthetic defect를 흘려보낼 수 있음 — 단, 정합 잔차 계산 흐름은 그대로 검증 못 함.

### 9.6 잔존 후속 후보

§7에서 명시된 4건은 모두 PFF02–PFF06으로 처리되었음. 신규로 식별된 후속 후보는 없음. 유일한 미완료는 §9.4의 런타임 스모크 테스트(라즈베리파이 의존)와 frontend tsc 검증.

