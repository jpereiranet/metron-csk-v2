-- 007_user_password_hash.sql
-- Database-backed logins must verify a password. Users without a hash cannot log in.
ALTER TABLE csk_gov.users ADD COLUMN IF NOT EXISTS password_hash text;
