#!/usr/bin/env python3
import argparse,json,sqlite3
from datetime import datetime,timezone
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',default='data/clean/clean_records.jsonl');p.add_argument('--db',default='data/telemetry.db');a=p.parse_args();Path(a.db).parent.mkdir(parents=True,exist_ok=True)
 con=sqlite3.connect(a.db,timeout=30);inserted=total=0
 try:
  con.execute('PRAGMA foreign_keys=ON');con.execute('PRAGMA journal_mode=WAL');con.executescript(Path('sql/schema.sql').read_text());con.execute('BEGIN IMMEDIATE')
  with open(a.input,encoding='utf-8') as f:
   for line in f:
    if not line.strip():continue
    r=json.loads(line);total+=1
    con.execute('''INSERT INTO devices VALUES(?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET first_seen_utc=MIN(devices.first_seen_utc,excluded.first_seen_utc),location=CASE WHEN devices.location='Unknown' THEN excluded.location ELSE devices.location END''',(r['device_id'],r['device_type'],r.get('location','Unknown'),r['timestamp_utc']))
    cur=con.execute('INSERT OR IGNORE INTO telemetry_readings(record_hash,device_id,timestamp_utc,temp_c,humidity_pct,status) VALUES(?,?,?,?,?,?)',(r['record_hash'],r['device_id'],r['timestamp_utc'],r['temp_c'],r['humidity_pct'],r['status']));inserted+=cur.rowcount
  report_path=Path('data/clean/quality_report.json'); quarantined=sum(x.get('rows_quarantined',0) for x in json.loads(report_path.read_text())) if report_path.exists() else 0
  con.execute('INSERT INTO ingestion_runs(started_at_utc,source_file,rows_read,rows_inserted,rows_quarantined,exit_status) VALUES(?,?,?,?,?,0)',(datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),a.input,total,inserted,quarantined));con.commit();print(f'processed={total} inserted={inserted} ignored={total-inserted}');return 0
 except Exception:con.rollback();raise
 finally:con.close()
if __name__=='__main__':raise SystemExit(main())
