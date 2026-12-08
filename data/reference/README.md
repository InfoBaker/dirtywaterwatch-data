# Reference files the ingesters read

Hand-kept or hand-extracted inputs that are not source data and not rebuilt by a fetch:

- `ma-portal-waterbody-crosswalk.csv`: MassDEP portal water-body names mapped to water records (portal_waterBody, water_slug, confidence, note).
- `me-cso-<year>-status-report.txt`: the text extracted from Maine DEP's annual CSO status report, read by the Maine annual ingester.
- `cbep-portland-cso-2015-2019.csv`: the Casco Bay Estuary Partnership's merged file of Portland's combined sewer overflows by storm and outfall (2015 to 2019), as published at commit 99cadaab, read by `ingest/me_cbep_portland_cso.py` for 2015 to 2018 (SHA256 checked).
- `portland-cso-2019-filing.csv`: a numbers-only extract of the City of Portland's 2019 "CSO Activity and Volumes" workbook in the same archive (storm, dates as filed and as read, outfall, cell; no names), read by the same ingester for 2019; `python -m ingest.me_cbep_portland_cso --extract` rebuilds it from the pinned workbook.
- `ma-springfield-cso-archive-2019-2023.json`: the Springfield Water and Sewer Commission's monthly CSO reports (January 2019 to April 2023) and annual sheets (2019 to 2022) as transcribed from its CSO Data Archive PDFs, each month checked against its Total row, October 2021 (no report online) the 2021 annual sheet's own October line for all outfalls combined; read by `ingest/ma_springfield_archive.py`; `python -m ingest.ma_springfield_archive --extract RAW_DIR` rebuilds it from the PDFs.
- `ne-mountain-time-counties.json`: the Nebraska counties (and the western part of Cherry County) that keep Mountain time under 49 CFR 71.7(c), with Census TIGERweb outlines, read by the eRule module to give a Nebraska event the zone of its own point (written by `scripts/ne_mountain_time_counties.py`).
- `ne-incorporated-places.json`: Nebraska's incorporated places with their class (city or village) from the Census Bureau's TIGERweb, read by `scripts/add_ne_operators.py` for the legal form of a town's plant.
- `tn-tdec-sewerof.json`: the operator's Sewer Overflow event report (TDEC's copy of record, Document Viewer classId SewerOF) for rows of TDEC's Events Report, keyed by the first 12 hex digits of the SHA-1 of the row's record id: the operator's point at three decimals, the Name of Receiving Water as written (an index into its list), the times of day, the answer "reached water", the document id and k of n; written by `scripts/tn_tdec_sewerof.py` (run by hand, resumable), joined by the events block's post hook (`ingest/tn_sewerof.py`).
- `oh-akron-left-map-confirmed.json`: the Akron overflow-map sites a person confirmed as removed when more than 4 left the map at once (each with the absence it covers, the date checked and what was checked), read by `ingest/oh_akron_cso.py`, which otherwise holds such a drop as a broken publish and keeps the feed failing.

The ingesters look here first, then in the research raw folder of the machine that built the file.
