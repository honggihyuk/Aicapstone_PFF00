-- 정렬 오차 각도 컬럼을 64-bit DOUBLE로 변경
-- 적용 대상: inspection_db.inspection_log
--
-- 배경:
--   ddl-auto=update 모드는 컬럼 타입 변경(ALTER MODIFY)을 자동 수행하지 않으므로
--   기존 FLOAT 컬럼을 DOUBLE로 직접 변경해야 한다.
--   기존 FLOAT 데이터는 DOUBLE로 안전하게 자동 변환된다(widening).
--
-- 적용 방법 (MySQL CLI 예):
--   mysql -u root -p inspection_db < backend/src/main/resources/db/V2__angle_error_deg_to_double.sql
--
-- 롤백(필요 시):
--   ALTER TABLE inspection_log MODIFY COLUMN angle_error_deg FLOAT NULL;

ALTER TABLE inspection_log
    MODIFY COLUMN angle_error_deg DOUBLE NULL;
