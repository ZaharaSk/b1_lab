-- 1. Anomaly rate by device
SELECT d.device_id,COUNT(t.reading_id) AS total_valid_readings,SUM(CASE WHEN t.status IN ('WARN','ERR') THEN 1 ELSE 0 END) AS warn_err_readings,ROUND(100.0*SUM(CASE WHEN t.status IN ('WARN','ERR') THEN 1 ELSE 0 END)/NULLIF(COUNT(t.reading_id),0),2) AS non_ok_percentage
FROM devices d LEFT JOIN telemetry_readings t ON t.device_id=d.device_id GROUP BY d.device_id ORDER BY non_ok_percentage DESC,d.device_id;

-- 2. Temperature increase greater than 4 C using LAG
WITH ordered AS (SELECT device_id,timestamp_utc,temp_c,LAG(temp_c) OVER(PARTITION BY device_id ORDER BY timestamp_utc) AS previous_temp_c,LAG(timestamp_utc) OVER(PARTITION BY device_id ORDER BY timestamp_utc) AS previous_timestamp_utc FROM telemetry_readings)
SELECT device_id,previous_timestamp_utc,timestamp_utc,previous_temp_c,temp_c,ROUND(temp_c-previous_temp_c,2) AS temperature_jump_c FROM ordered WHERE previous_temp_c IS NOT NULL AND temp_c-previous_temp_c>4.0 ORDER BY device_id,timestamp_utc;

-- 3. 15-minute UTC buckets by device type
SELECT d.device_type,strftime('%Y-%m-%dT%H:',t.timestamp_utc)||printf('%02d',(CAST(strftime('%M',t.timestamp_utc) AS INTEGER)/15)*15)||':00Z' AS bucket_start_utc,ROUND(MIN(t.temp_c),2) AS min_temp_c,ROUND(AVG(t.temp_c),2) AS avg_temp_c,ROUND(MAX(t.temp_c),2) AS max_temp_c
FROM telemetry_readings t JOIN devices d ON d.device_id=t.device_id GROUP BY d.device_type,bucket_start_utc ORDER BY bucket_start_utc,d.device_type;

-- 4. Cumulative inserted count across ingestion runs must equal persisted readings.
-- This works with the specified schema, which has no per-reading source_file column.
WITH persisted AS (SELECT COUNT(*) AS actual_rows FROM telemetry_readings), reported AS (SELECT COALESCE(SUM(rows_inserted),0) AS cumulative_reported_inserts FROM ingestion_runs)
SELECT ir.run_id,ir.source_file,ir.rows_read,ir.rows_inserted,ir.rows_quarantined,reported.cumulative_reported_inserts,persisted.actual_rows,CASE WHEN reported.cumulative_reported_inserts=persisted.actual_rows THEN 'ZERO_DISCREPANCY' ELSE 'DISCREPANCY' END AS audit_result
FROM ingestion_runs ir CROSS JOIN reported CROSS JOIN persisted ORDER BY ir.run_id;
