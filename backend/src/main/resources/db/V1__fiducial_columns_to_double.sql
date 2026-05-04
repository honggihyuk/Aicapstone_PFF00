-- 피듀셜 좌표 컬럼을 sub-pixel(DOUBLE)로 변경
-- 적용 대상: inspection_db.inspection_log
--
-- 배경:
--   ddl-auto=update 모드는 컬럼 타입 변경(ALTER MODIFY)을 자동 수행하지 않으므로
--   기존 INT 컬럼을 DOUBLE로 직접 변경해야 한다.
--   기존 INT 데이터는 DOUBLE로 안전하게 자동 변환된다.
--
-- 적용 방법 (MySQL CLI 예):
--   mysql -u root -p inspection_db < backend/src/main/resources/db/V1__fiducial_columns_to_double.sql
--
-- 롤백(필요 시):
--   ALTER TABLE inspection_log MODIFY COLUMN fiducial1_x INT NULL;
--   ALTER TABLE inspection_log MODIFY COLUMN fiducial1_y INT NULL;
--   ALTER TABLE inspection_log MODIFY COLUMN fiducial2_x INT NULL;
--   ALTER TABLE inspection_log MODIFY COLUMN fiducial2_y INT NULL;

ALTER TABLE inspection_log
    MODIFY COLUMN fiducial1_x DOUBLE NULL,
    MODIFY COLUMN fiducial1_y DOUBLE NULL,
    MODIFY COLUMN fiducial2_x DOUBLE NULL,
    MODIFY COLUMN fiducial2_y DOUBLE NULL;
