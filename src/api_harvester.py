#!/usr/bin/env python3
import argparse,json,logging,random,time,urllib.error,urllib.parse,urllib.request
from pathlib import Path

def get_page(base,page,token,strict=False):
 q=urllib.parse.urlencode({'page':page,'limit':25,'strict':int(strict)})
 req=urllib.request.Request(base.rstrip('/')+'/v1/events?'+q,headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
 try:
  with urllib.request.urlopen(req,timeout=10) as r:return r.status,dict(r.headers.items()),r.read()
 except urllib.error.HTTPError as e:return e.code,dict(e.headers.items()),e.read()

def fetch(base,page,token,log):
 retries=0; strict=False
 while True:
  status,headers,raw=get_page(base,page,token,strict)
  if status==200:
   try:
    obj=json.loads(raw.decode('utf-8','strict'))
    if not isinstance(obj,dict) or not isinstance(obj.get('events'),list):raise ValueError('missing events array')
    return obj['events']
   except (UnicodeDecodeError,json.JSONDecodeError,ValueError) as e:
    log.error('status=%s headers=%r page=%s parse_error=%s raw_offset=%s raw=%r',status,headers,page,e,getattr(e,'pos',None),raw)
    if not strict:strict=True;continue
    raise
  if status==401:raise PermissionError('HTTP 401 Unauthorized')
  if status==429:
   delay=float(headers.get('Retry-After','1'));log.warning('429; sleeping exactly %s seconds',delay);time.sleep(delay);continue
  if status==503:
   if retries>=4:raise TimeoutError('503 retry limit exceeded')
   delay=min(16,.5*2**retries)+random.uniform(0,.25);retries+=1;log.warning('503 retry %s/4 after %.2fs',retries,delay);time.sleep(delay);continue
  raise RuntimeError(f'unexpected HTTP status {status}: {raw!r}')

def main():
 p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8088');p.add_argument('--token',default='b1-token');p.add_argument('--output',default='data/raw/harvested_api.json');p.add_argument('--spool',default='data/raw/harvested_api.spool.jsonl');p.add_argument('--log',default='logs/harvester.log');a=p.parse_args()
 Path(a.log).parent.mkdir(parents=True,exist_ok=True);logging.basicConfig(filename=a.log,level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s');log=logging.getLogger('harvester')
 events=[];page=1
 try:
  Path(a.spool).write_text('',encoding='utf-8')
  while True:
   batch=fetch(a.url,page,a.token,log)
   if not batch:break
   events.extend(batch)
   with open(a.spool,'a',encoding='utf-8') as f:
    for event in batch:f.write(json.dumps({'page':page,'event':event})+'\n')
   log.info('page=%d records=%d total=%d',page,len(batch),len(events));page+=1
  tmp=a.output+'.tmp';Path(tmp).write_text(json.dumps(events,indent=2)+'\n',encoding='utf-8');Path(tmp).replace(a.output)
  log.info('SUCCESS events=%d pages=%d',len(events),page-1);return 0
 except PermissionError as e:log.error('%s',e);return 3
 except TimeoutError as e:log.error('%s',e);return 4
 except Exception:log.exception('harvester failed');return 1
if __name__=='__main__':raise SystemExit(main())
