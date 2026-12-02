#!/usr/bin/env python3
import argparse,csv,hashlib,json,math,re,sys
from datetime import datetime,timezone
from pathlib import Path
CSV_ID=re.compile(r'^S-[0-9]{2}$');API_ID=re.compile(r'^esp32-paris-[0-9]{2}$');DECIMAL=re.compile(r'(?<=\d),(?=\d)')
def trim(x):
 if isinstance(x,str):return DECIMAL.sub('.',x.strip())
 if isinstance(x,dict):return {str(k).strip():trim(v) for k,v in x.items()}
 if isinstance(x,list):return [trim(v) for v in x]
 return x
def validate_record(r,now=None):
 now=now or datetime.now(timezone.utc)
 try:
  r=trim(r);src=r['source_type'];dev=r.get('device_id');pat=API_ID if src=='ESP32_API' else CSV_ID
  if not isinstance(dev,str) or not pat.fullmatch(dev):raise ValueError('DEVICE_ID_INVALID: device_id pattern mismatch')
  ts=r.get('timestamp_utc')
  if not isinstance(ts,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',ts):raise ValueError('TIMESTAMP_FORMAT: expected YYYY-MM-DDTHH:MM:SSZ')
  t=datetime.strptime(ts,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
  if not datetime(2026,1,1,tzinfo=timezone.utc)<=t<=now:raise ValueError('TIMESTAMP_RANGE: timestamp outside allowed range')
  for field,lo,hi in [('temp_c',-40,85),('humidity_pct',0,100)]:
   v=r.get(field)
   if isinstance(v,bool) or v is None or str(v).lower() in ('nan','inf','-inf','n/a','null',''):raise ValueError(field.upper()+'_INVALID: finite numeric value required')
   try:v=float(v)
   except (ValueError,TypeError):raise ValueError(field.upper()+'_INVALID: not numeric')
   if not math.isfinite(v):raise ValueError(field.upper()+'_INVALID: not finite')
   if not lo<=v<=hi:raise ValueError(field.upper()+'_OUT_OF_RANGE: '+field+' outside bounds')
   r[field]=v
  if r.get('status') not in ('OK','WARN','ERR'):raise ValueError('STATUS_INVALID: invalid status enum')
  return True,r,None
 except Exception as e:
  msg=str(e);code,_,detail=msg.partition(': ');return False,None,{'error_code':code or 'VALIDATION_ERROR','error_detail':detail or msg}
def csv_rows(path):
 text=Path(path).read_bytes().decode('utf-8',errors='strict');lines=text.splitlines();dialect=';' if lines[0].count(';')>lines[0].count(',') else ','
 # The provided C daemon emits headerless semicolon records; the original CSV has a header.
 if any(name in lines[0] for name in ('sensor_id','timestamp','temp_c')):
  iterator=csv.DictReader(lines,delimiter=dialect,strict=True)
  for n,row in enumerate(iterator,2):
   yield n,{'source_type':'SENSOR_CSV','record_id':None,'device_id':row.get('sensor_id'),'timestamp_utc':row.get('timestamp'),'temp_c':row.get('temp_c'),'humidity_pct':row.get('humidity'),'status':row.get('status')}
 else:
  for n,values in enumerate(csv.reader(lines,delimiter=dialect,strict=True),1):
   row=dict(zip(('sensor_id','timestamp','temp_c','humidity','status'),values))
   yield n,{'source_type':'SENSOR_CSV','record_id':None,'device_id':row.get('sensor_id'),'timestamp_utc':row.get('timestamp'),'temp_c':row.get('temp_c'),'humidity_pct':row.get('humidity'),'status':row.get('status')}
def api_rows(path):
 data=json.loads(Path(path).read_bytes().decode('utf-8',errors='strict'))
 for n,e in enumerate(data,1):
  try:
   readings=e.get('readings');temps=[x.get('val') for x in readings if isinstance(x,dict) and x.get('metric')=='temp'];hums=[x.get('val') for x in readings if isinstance(x,dict) and x.get('metric')=='humidity']
   if len(temps)!=1 or len(hums)!=1:raise ValueError('READINGS_SCHEMA: exactly one temp and humidity required')
   active=e.get('active')
   if not isinstance(active,bool):raise ValueError('ACTIVE_INVALID: active must be boolean')
   yield n,{'source_type':'ESP32_API','record_id':e.get('event_id'),'device_id':e.get('device_id'),'timestamp_utc':e.get('timestamp'),'temp_c':temps[0],'humidity_pct':hums[0],'status':'OK' if active else 'ERR'}
  except Exception as ex:
   msg=str(ex);code,_,detail=msg.partition(': ');yield n,{'__bad__':{'error_code':code,'error_detail':detail,'raw_payload':e}}
def process(path,kind,clean,quarantine,seen,now):
 accepted=rejected=read=0
 try:iterator=api_rows(path) if kind=='api' else csv_rows(path)
 except Exception as e:iterator=[(None,{'__bad__':{'error_code':'FILE_PARSE_ERROR','error_detail':str(e),'raw_payload':None}})]
 for line,r in iterator:
  read+=1
  if '__bad__' in r:ok=False;rec=None;err=r['__bad__']
  else:ok,rec,err=validate_record(r,now)
  if ok:
   fp=json.dumps([rec['device_id'],rec['timestamp_utc'],rec['temp_c'],rec['humidity_pct']],separators=(',',':'));h=hashlib.sha256(fp.encode()).hexdigest()
   if h not in seen:
    seen.add(h);rec.update(record_hash=h,device_type=rec['source_type'],location='Paris' if rec['source_type']=='ESP32_API' else 'Unknown');clean.write(json.dumps(rec,allow_nan=False)+'\n');accepted+=1;continue
   err={'error_code':'DUPLICATE_RECORD','error_detail':'Exact SHA-256 fingerprint already accepted'}
  rejected+=1;quarantine.write(json.dumps({'quarantine_ts':now.strftime('%Y-%m-%dT%H:%M:%SZ'),'source_file':Path(path).name,'line_number':line,'error_code':err['error_code'],'error_detail':err['error_detail'],'raw_payload':err.get('raw_payload',r)},default=str)+'\n')
 rate=rejected/read if read else 0;print(f'{path}: read={read} accepted={accepted} rejected={rejected} rate={rate:.1%}');return {'source_file':Path(path).name,'rows_read':read,'rows_inserted':accepted,'rows_quarantined':rejected,'rejection_rate':rate}
def main():
 p=argparse.ArgumentParser();p.add_argument('--include-api',action='store_true');p.add_argument('--csv',default='data/raw/raw_telemetry.csv');p.add_argument('--daemon',default='data/raw/daemon_burst.csv');p.add_argument('--api',default='data/raw/harvested_api.json');p.add_argument('--clean-output',default='data/clean/clean_records.jsonl');p.add_argument('--quarantine-output',default='data/quarantine/rejected.jsonl');p.add_argument('--report-output',default='data/clean/quality_report.json');a=p.parse_args();now=datetime.now(timezone.utc).replace(microsecond=0);seen=set();reports=[]
 Path(a.clean_output).parent.mkdir(parents=True,exist_ok=True);Path(a.quarantine_output).parent.mkdir(parents=True,exist_ok=True);Path(a.report_output).parent.mkdir(parents=True,exist_ok=True)
 with open(a.clean_output,'w',encoding='utf-8') as c,open(a.quarantine_output,'w',encoding='utf-8') as q:
  for f,k in [(a.csv,'csv'),(a.daemon,'csv')]+([(a.api,'api')] if a.include_api and Path(a.api).exists() else []):
   if Path(f).exists():reports.append(process(f,k,c,q,seen,now))
 Path(a.report_output).write_text(json.dumps(reports,indent=2)+'\n',encoding='utf-8')
 failed=[x['source_file'] for x in reports if x['rejection_rate']>.25]
 if failed:print('DATA_QUALITY_CIRCUIT_OPEN: '+', '.join(failed),file=sys.stderr);return 5
 return 0
if __name__=='__main__':raise SystemExit(main())
