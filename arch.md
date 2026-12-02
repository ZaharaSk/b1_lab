# Telemetry ingestion architecture

```text
C sensor daemon --semicolon CSV--> data/raw/daemon_burst.csv --+
                                                               |
Remote API --HTTP/Bearer--> api_harvester.py --> harvested_api.json
                                                               |
                         UNTRUSTED INPUT BOUNDARY              |
                                                               v
                                                        quality_gate.py
                                      UTF-8/dialect/normalization/validation
                                              /                 \
                                             v                   v
                                  clean_records.jsonl       rejected.jsonl
                                             |
                                  >25% rejection circuit breaker
                                             |
                                         db_loader.py
                                   BEGIN IMMEDIATE / UPSERT
                                             |
                                       telemetry.db
                                  devices / readings / runs
                                             |
                                        analytics.sql
```

Trust boundaries: all file bytes and HTTP payloads are untrusted until decoded, parsed, normalized and validated. 401 stops API harvesting; 429 follows Retry-After; 503 uses bounded exponential backoff with jitter. Malformed records are quarantined. Disk/spool failures stop processing. SQLite writes occur in one immediate transaction and roll back on error. WAL supports concurrent readers. The quality gate blocks promotion when any input's rejection rate exceeds 25%.
