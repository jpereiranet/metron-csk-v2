-- 006_access_log_retention.sql
-- Monthly partitioning and retention management for csk_gov.access_log (M8).

CREATE OR REPLACE FUNCTION csk_gov.ensure_access_log_partition(target_month date)
RETURNS text
LANGUAGE plpgsql
AS $$
DECLARE
  month_start date := date_trunc('month', target_month)::date;
  month_end   date := (month_start + interval '1 month')::date;
  part_name   text := format('access_log_%s', to_char(month_start, 'YYYY_MM'));
BEGIN
  EXECUTE format(
    'CREATE TABLE IF NOT EXISTS csk_gov.%I PARTITION OF csk_gov.access_log
     FOR VALUES FROM (%L) TO (%L)',
    part_name,
    month_start,
    month_end
  );
  RETURN part_name;
END;
$$;

CREATE OR REPLACE FUNCTION csk_gov.drop_expired_access_log_partitions(retain_months int)
RETURNS text[]
LANGUAGE plpgsql
AS $$
DECLARE
  cutoff      date := (date_trunc('month', current_date) - make_interval(months => retain_months))::date;
  dropped     text[] := '{}';
  rec         record;
  part_month  date;
BEGIN
  IF retain_months < 1 THEN
    RAISE EXCEPTION 'retain_months must be >= 1, got %', retain_months;
  END IF;

  FOR rec IN
    SELECT c.relname
    FROM pg_inherits i
    JOIN pg_class c ON c.oid = i.inhrelid
    JOIN pg_class p ON p.oid = i.inhparent
    JOIN pg_namespace n ON n.oid = p.relnamespace
    WHERE n.nspname = 'csk_gov'
      AND p.relname = 'access_log'
      AND c.relname ~ '^access_log_[0-9]{4}_[0-9]{2}$'
  LOOP
    part_month := to_date(substring(rec.relname FROM 'access_log_([0-9]{4}_[0-9]{2})'), 'YYYY_MM');
    IF part_month < cutoff THEN
      EXECUTE format('DROP TABLE IF EXISTS csk_gov.%I', rec.relname);
      dropped := array_append(dropped, rec.relname);
    END IF;
  END LOOP;

  RETURN dropped;
END;
$$;
