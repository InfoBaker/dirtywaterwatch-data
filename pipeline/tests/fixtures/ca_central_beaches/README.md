# California central county fixtures

Captured Nov. 28, 2026 using the coordinator's via-proxy.py helper. Only county
station fields, source definitions and bulletin/table content needed by tests are
included. No contact or customer fields occur in these fixtures. Synthetic
revisions are made explicitly in tests (SLO sewage/rain status and volume,
Ventura lifting and station collisions, and outage/duplicate scenarios).

- ventura.html: selected rows from Ventura's posting log, including the source's
  invalid 20206 removal years. The live page repeats many rows across two tables.
- sb.json and sb-layer.json: first two Santa Barbara ocean-monitoring stations and
  field metadata. StatusDate is a status date, not an issue/publication timestamp.
- slo.json and slo-layer.json: first two SurfSafeSLO stations and the county's
  advisory-message domain. Geometry was requested with outSR=4326.
- sm.html: San Mateo's Nov. 25 bulletin, with its separate Nov. 23 sample date.

URLs are defined in the corresponding source readers and source YAMLs. Full live
captures, county-point responses, yearly counts and checked URLs are in the task
report directory, not committed fixtures.
