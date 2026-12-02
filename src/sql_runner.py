#!/usr/bin/env python3
import sqlite3,sys
path=sys.argv[1] if len(sys.argv)>1 else 'sql/analytics.sql'
con=sqlite3.connect('data/telemetry.db')
source=open(path,encoding='utf-8').read();buf='';index=0
for line in source.splitlines(True):
    # Strip full-line SQL comments so they do not hide the first SELECT in a statement.
    if not buf.strip() and line.lstrip().startswith('--'):
        continue
    buf+=line
    if sqlite3.complete_statement(buf):
        statement=buf.strip();buf=''
        if not statement:continue
        index+=1;cur=con.execute(statement)
        if cur.description:
            names=[x[0] for x in cur.description];rows=cur.fetchall()
            print(f'\nQUERY {index}: {len(rows)} rows')
            print(' | '.join(names))
            for row in rows:print(' | '.join('' if x is None else str(x) for x in row))
con.close()
