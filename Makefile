# DirtyWaterWatch pipeline (docs/plan.md §5). Run from the project root.
#   make setup     create pipeline/.venv (requests, pyyaml, shapely, pytest)
#   make ingest    run every feed module in pipeline/ingest/ (helpers marked "not a feed" and
#                  INGEST_SKIP are left out), then the modules in INGEST_EXTRA (conditions); one
#                  failing feed does not stop the others. New York: ny_beaches_habs, ny_dec_spills_farm
#                  (DEC's spill incidents on data.ny.gov whose material names manure or another livestock waste:
#                  farm waste releases, one record per spill; the count and the rows once a day, 2 requests; event
#                  ny-dec-spills-farm; state data/build/ny-dec-spills-farm-state.json), ny_sprtk,
#                  ny_sprtk_history, ny_sprtk_web, nyc_dep_advisories (sorted order matters:
#                  ny_sprtk_history and ny_sprtk_web dedupe against the ny_sprtk events file, so they
#                  must run after ny_sprtk; ny_sprtk_history, the older workbook of 2013 to August 2021,
#                  asks DEC at most weekly with If-Modified-Since). Pennsylvania:
#                  pa_alcosan (SOAK log pages 1-3 + news posts; `--backfill` once to load 2025-),
#                  pa_crw (stub: licence, fetches nothing), pa_erie (last 30 days; `--backfill` from
#                  2025-01-01), pa_habs_beaches (PA DOH HAB layer + Erie County beach sheets),
#                  pa_phila_csocast (snapshot state machine, events dated to the poll); pa_waters is a
#                  helper (no __main__). New Jersey:
#                  INGEST_PRE nj_outfalls first (NJDEP CSO outfall layer -> data/build/nj-cso-outfalls.json,
#                  refetched weekly; nj_echo_monthly joins it), then the feeds nj_beaches, nj_ccmua (CCMUA's
#                  one-outfall gate status, events dated to the poll), nj_echo_monthly
#                  (ECHO asked once a month per permit), nj_hab, and after them INGEST_SNAPSHOTS
#                  nj_cso_likely (data/build/nj-cso-likely.json for the rain-likely rule; no events).
#                  nj_beaches --backfill (incident CSVs, 2025 to this year) is run by hand. Maryland:
#                  md_aa_health_closings (Anne Arundel health closings), md_baltimore_sso (City DPW SSO
#                  layer), md_mde_overflows (MDE statewide table; sorted order matters: it marks its
#                  copies of City SSOs duplicate_of the md-baltimore-sso records, so it runs after);
#                  md_mde_afo_violations (MDE's animal feeding operation violations whose inspector's text records
#                  livestock waste moving outside its storage: farm waste releases, one record per inspection; the data set's description once a day, its count and
#                  rows when MDE reloads it; event md-mde-afo-violations-farm; state
#                  data/build/md-mde-afo-violations-farm-state.json), md_mde_fish_kills (MDE's yearly fish kill
#                  reports, the kills it attributes to manure or other livestock waste: farm waste releases, one
#                  record per kill number; the fish kill page once a day and each report it links by a conditional
#                  GET, a report read again when its size or date changes; event md-mde-fish-kills-farm; state
#                  data/build/md-mde-fish-kills-farm-state.json), md_mde_afo_inspections (MDE's animal feeding
#                  operation inspections, each new inspection's document list and report read once, one request a
#                  second, the inspections whose report states livestock waste leaving where it is kept: farm waste
#                  releases, one record per visit; event md-mde-afo-inspections-farm; state
#                  data/build/md-mde-afo-inspections-farm-state.json), md_mde_afo_complaints (MDE's animal feeding
#                  operation complaints as complaints; the data set's description once a day, its count and rows when
#                  MDE reloads it; event md-mde-afo-complaints-farm; state data/build/md-mde-afo-complaints-farm-state.json);
#                  md_waters is a helper (`python -m ingest.md_waters --extract` re-extracts waters-md.json).
#                  Connecticut: ct_deep_spills_farm (DEEP's spill log, its two tables of 1996 to June 2022 and of July
#                  2022 on, the reports since 2000 that name manure or other livestock waste: farm waste complaints;
#                  each table's update time once a day, its rows, paged, when it changes; event ct-deep-spills-farm;
#                  state data/build/ct-deep-spills-farm-state.json).
#                  Massachusetts: ma_massdep (MassDEP's portal), then ma_somerville_cso and ma_springfield_aquasight
#                  (Springfield's live CSO map) and operator_mail (sorted order matters: each links its records as
#                  duplicates of the ma-massdep events file of the same run, so they run after it).
#                  ma_springfield_archive reads a committed transcript of Springfield's monthly CSO reports, 2019 to
#                  2023 (data/reference/; `python -m ingest.ma_springfield_archive --extract RAW_DIR` rebuilds it from
#                  the PDFs); month-precision totals, no request.
#                  Virginia: va_alexrenew_cso (status layer snapshot state machine: poll every 15
#                  minutes), va_deq_prep (DEQ PReP sewage reports, last 30 days; `--backfill` from
#                  2025-01-01), va_deq_prep_manure (DEQ PReP reports that name manure: farm waste releases, one record
#                  per report; the PReP table's count and rows each run, 2 requests; after va_deq_prep, whose events
#                  file marks its sewage-related duplicates; state data/build/va-deq-prep-manure-state.json),
#                  va_richmond_cso (Richmond monthly workbooks; `--backfill` from
#                  January 2025), va_vdh_advisories (VDH issued/lifted releases; `--backfill` pages
#                  back to 2025); va_waters is a helper ("not a feed"; `python -m ingest.va_waters`
#                  re-extracts waters-va.json and the VA rows of waters-mid-atlantic.csv)
#                  North Carolina: nc_dwr_sso (DWR SSO layers, every Sanitary_Sewer_Overflows_since_Jan_<year>
#                  layer found; `--backfill` once for September 2022 - December 2025), nc_rwq_advisories (DMF
#                  coastal station status snapshot, advisory spells), nc_algal_blooms (DWR bloom reports;
#                  `--backfill` once for the 2020 - March 2026 archive layer) and nc_deq_press_releases (DEQ's press
#                  releases about animal waste releases from farms: farm waste releases, one record per event; list
#                  pages 0 and 1 each run and up to five release pages, the known releases since 2020 read once; state
#                  data/build/nc-deq-press-releases-animal-waste-state.json) and nc_deq_afo_complaints (DEQ's quarterly
#                  lists of complaints about animal feeding operations with a violation determined: farm waste
#                  complaints; the page and a conditional request per list once a day, a list read when it changes;
#                  event nc-deq-afo-complaints-violations; state data/build/nc-deq-afo-complaints-violations-state.json)
#                  Generic feeds (docs/generic-ingesters.md): every data/sources/<id>.yaml whose fetch block says
#                  live: true runs as `python -m ingest.generic <id>`, sorted by id (a block's `after` first; a live
#                  block whose module is still a feed is refused; --list problems print "!!"), after every module and before
#                  INGEST_SNAPSHOTS (so a generic feed can dedupe against a module's events file); blocks with
#                  live: false (ports being compared with their modules) are not run.
#                  Florida: fl_dep_pnp (DEP Public Notice of Pollution, last 30 days; `--backfill` once
#                  for every notice since 2017), fl_miami_dade_sso (RER/DERM all-utility county history;
#                  runs after fl_dep_pnp and links matching records to one DEP event, including on a failed read),
#                  fl_dep_habs (DEP algal bloom visits), fl_doh_beaches
#                  (Healthy Beaches result pages: a full pass starts at most every 20 hours and is spread over
#                  hourly runs, at most 6 minutes of pages a run, resumed where it stopped)
#                  Michigan: mi_egle_mienviro (EGLE MiEnviro CSO/SSO List: every open report and the completed
#                  reports that started in the last 60 days; `--backfill [--from YEAR]` once, default from 2001,
#                  resumable, about 18 minutes for 2001-2026) and mi_egle_beaches (EGLE MiEnviro's beach export:
#                  every closure and contamination advisory since 1994 with EGLE's reason, one CSV a run; the beach
#                  list at most once a day) and mi_egle_peas_farm (the PEAS hotline's call log, the calls about manure
#                  or other livestock waste since 2000: farm waste complaints; the workbook's Last-Modified once a
#                  day, the workbook when it changes; event mi-egle-peas-farm; state
#                  data/build/mi-egle-peas-farm-state.json) and mi_egle_nsite_cafo_compliance (EGLE's discharge
#                  violations at animal feeding operations and their land application fields, from the MiEnviro map
#                  explorer's exports: the violations, sites and permits of every farm site type, once a day, about 36
#                  requests; one record per evaluation's discharge violations since 2000; event
#                  mi-egle-nsite-cafo-compliance; state data/build/mi-egle-nsite-cafo-compliance-state.json)
#                  Washington: wa_ecology_spills (Ecology's sewage spill list, RCW 90.48.636: the whole layer every
#                  run, every report since mid-2026, so no backfill) and the generic snapshot block
#                  wa-kc-cso-status-csv (King County / Seattle CSO status file, events dated to the poll); EPA's
#                  eRule tables carry JBLM and Puyallup (echo_sewer_overflow_events)
#                  California: ca_swrcb_ciwqs_spills (State Water Board CIWQS spill file: If-Modified-Since, a
#                  304 most hours and about 11 MB once a day; spills of the last 60 days and those on record;
#                  `--backfill` once for every spill since June 2023), ca_swrcb_ciwqs_sso_2006 (the Board's spill
#                  history under the 2006 order, SSO.txt, 2007 to June 2023: Category 1 only, read at most weekly with
#                  If-Modified-Since, about 52 MB; a spill also in Cat1-2-3-Spills.txt is kept there; sorted order
#                  matters: it reads the events file of ca_swrcb_ciwqs_spills, which runs before it), ca_sfpuc_beaches (SFPUC beach map snapshot:
#                  the combined sewer discharge sign and postings), ca_swrcb_fhab (FHAB bloom reports) and
#                  ca_lacounty_beaches (county KML and paged ocean notices), ca_long_beach_water_quality
#                  (city conditions table), with ca_local_beach_link after the feeds for statewide copies;
#                  ca_beachwatch (Beach Watch postings and closures; `--backfill` once for 1985 on), both read
#                  only when their data.ca.gov table changes; ca_datagov is a helper. ca_sd_beaches reads
#                  San Diego current actions hourly; ca_oc_beaches reads Orange current notices hourly and
#                  annual closure charts daily. ca_county_beach_link links Beach Watch copies after feeds,
#                  before BEACON is relinked; county actions stay in the beach category.
#                  ca_swrcb_enforcement_animal (the Water Boards' enforcement actions at dairies and other animal
#                  facilities whose description, in the board's own words, states a release of waste: farm waste
#                  releases, one record per action; the resource's description once a day, its count and rows when the board reloads it;
#                  event ca-swrcb-enforcement-animal; state data/build/ca-swrcb-enforcement-animal-state.json).
#                  Illinois: echo_sewer_overflow_events (EPA's overflow tables, IL permits: the statewide record),
#                  il_mwrd_possible_cso (MWRD's daily-reset map of possible CSO events, polled), il_mwrd_lake_reversals
#                  (MWRD's table of reversals to Lake Michigan since 1985; needs pdftotext), il_idph_beachguard (IDPH's
#                  list of beach advisories in effect and each listed beach's page) and il_iema_hazmat (IEMA's hazardous
#                  materials incident reports of manure and other livestock waste: farm waste releases; the weekly CSV's
#                  Last-Modified once a day, the file when it changes; event il-iema-hazmat-farm; state
#                  data/build/il-iema-hazmat-farm-state.json); il_mwrd is a helper
#                  Arizona: echo_sewer_overflow_events (EPA's overflow tables, AZ permits: the statewide record of
#                  AZPDES overflows and bypasses, with ADEQ's waterbody identifiers named from
#                  data/reference/az-adeq-wbids.json; scripts/az_adeq_wbids.py refreshes that file by hand)
#                  South Dakota: echo_sewer_overflow_events (EPA's overflow tables, SD permits: the statewide record,
#                  the 5-day written reports; times in the zone of the event's point, Mountain or Central, from
#                  data/reference/sd-mountain-time-counties.json, written by scripts/sd_mountain_time_counties.py),
#                  sd_danr_hab_advisories (the list of the year's bloom advisories on DANR's HAB page)
#                  Mississippi: echo_sewer_overflow_events (EPA's overflow tables, MS permits in Central time: the
#                  statewide record; MDEQ posts none), ms_mdeq_water_contact (MDEQ's news releases: water contact
#                  advisories issued and lifted, the standing Pearl River advisory), ms_mdeq_beaches (MDEQ's
#                  beach layer: advisories, closures and coastal blooms on both flags and MDEQ's start date) and
#                  ms_jxn_sewer_quarterly (JXN Water's quarterly sewer reports to the court for Jackson: every overflow
#                  by month with its start, street, volume, basin and status; index pages at most every 6 hours, each
#                  report once; `--backfill` once for Q1 2024 on; runs after echo_sewer_overflow_events and links to it)
#                  Georgia: ga_dekalb_cd_quarterly (DeKalb County's consent-decree quarterly SSO reports: spills and
#                  overflows from the time reported to the restoration; index at most every 6 hours, each report once;
#                  `--backfill` once for Q1 2012 on; links to the previous run's ga_epd_spills events file),
#                  ga_epd_spills and ga_dnr_beaches, and ga_epd_cts_animal_operations (EPD's Complaint Tracking
#                  System, the concluded complaints filed under its concern for confined animal operations: farm waste
#                  complaints; the first run every year's list from 2000 and every complaint's page, up to 25
#                  minutes a run; then the list of the current year and the year before each run, each new or changed
#                  complaint's page once; event ga-epd-cts-animal-operations; state
#                  data/build/ga-epd-cts-animal-operations-state.json)
#                  Nebraska: echo_sewer_overflow_events (EPA's overflow tables, NE permits: the statewide record, each
#                  event in the zone of its own point, data/reference/ne-mountain-time-counties.json) and the generic
#                  ArcGIS block ne-dwee-beachwatch (DWEE Beach Watch: microcystin health alerts and elevated E. coli)
#                  Alaska: echo_sewer_overflow_events (EPA's overflow tables, AK permits: the only dated record;
#                  Alaska time, Hawaii-Aleutian for a point in the Aleutians west of 169 30 W); Juneau's CSO notice page is a
#                  register row read by notification_pages
#                  New Mexico: echo_sewer_overflow_events (EPA's overflow tables, NM permits and the Navajo Nation's
#                  reports located in New Mexico: the only public record of New Mexico overflows; NMED's own notices
#                  under 20.6.2.1203 NMAC are not published), and the generic block nm-nmed-hab-mapper (NMED's HAB
#                  advisory map layer, blooms; ingest/nm_transforms.py)
#                  Kentucky: echo_sewer_overflow_events (EPA's overflow tables, KY permits: Kentucky's own system sent
#                  its reports for December 2025 and January 2026 only; Eastern or Central time by the event's
#                  county, data/reference/ky-central-time-counties.json), ky_louisville_msd (Louisville MSD's
#                  Overflow Advisory Level banner, polled: MSD-01 advisories and MSD-02 notices; the state file
#                  data/build/ky-louisville-msd-state.json is the archive) and the generic block ky-dow-hab-viewer
#                  (the Division of Water's HAB Viewer layer, blooms; ingest/ky_transforms.py), ky_dow_swimming_advisories
#                  (the Division's standing swimming advisories page, read as standing advisories; its state file
#                  data/build/ky-dow-swimming-advisories-state.json); SD1's rain rule is in
#                  data/rules.json rain_likely.fallback.by_permit
#                  Hawaii: hi_doh_cwb_events (the Department of Health Clean Water Branch's events endpoint, the newest
#                  500 advisories every run: sewage spill and permit exceedance advisories in the Department's own
#                  window, Brown Water Advisories as rainfall advisories, beach advisories and retest notices; placed
#                  by the names the notices give, per island; no history backfill: the endpoint ignores paging; an
#                  advisory the farm reader keeps is left to it) and hi_doh_cwb_farm (the same service's Sewage Spill
#                  advisories whose own words name livestock waste, whole since 2009: farm waste releases in the
#                  Department's own window; one request once a day; state data/build/hi-doh-cwb-farm-state.json),
#                  then hi_doh_iheer_farm (the Hazard Evaluation and Emergency Response Office's incidents whose own
#                  words name livestock waste, from 2000: the whole list, one request once a week; sorted order
#                  matters: it marks its copies of a Clean Water Branch farm advisory duplicate_of that record, so it
#                  runs after hi_doh_cwb_farm; state data/build/hi-doh-iheer-farm-state.json)
#                  Maine: me_dep_hoss_spills_farm (DEP's bulk spill tables: the reports, narratives and log notes that
#                  name manure or another livestock waste released, from 2000: farm waste releases, one record per spill
#                  number; six conditional requests once a day and the six files whole after an export; state
#                  data/build/me-dep-hoss-spills-farm-state.json)
#                  Alabama: al_adem_sso (ADEM's SSO report layers: every report filed through AEPACS since 2012, posted
#                  within minutes, with the live map's received time and cause; the last 60 days each hour, the whole
#                  layer every 20 hours) and al_adem_beaches (ADEM and ADPH's coastal beach monitoring layer: an
#                  advisory code other than 11 opens a beach advisory) and al_jefferson_county_soa (Jefferson County
#                  Environmental Services' overflow advisories page: the current year's CSV export hourly, each
#                  advisory with its time, street, named creek and point; ADEM's copy of the same overflow is kept)
#                  Texas: the generic Socrata block tx-tceq-sso-opendata (TCEQ's Sanitary Sewer Overflows table since
#                  2010: dates only, no locations, published in batches months late; read only when its rowsUpdatedAt
#                  moves, if_changed; ingest/tx_transforms.py; operators by data/reference/tx-tceq-permits.json, rebuilt
#                  by scripts/tx_permit_crosswalk.py) and the generic ArcGIS block tx-glo-beach-watch (Texas Beach
#                  Watch's coastal stations: High is the program's advisory, Medium its label) and
#                  tx_houston_sso_monthly (Houston's consent-decree monthly SSO tables: start and end to the minute,
#                  street, gallons, the reached-water flag; no water, so placed only by TCEQ's record of the same
#                  overflow, which it marks as the row's duplicate in TCEQ's events file; --backfill from 2024;
#                  tx_houston_tceq_link links again after the generic readers, in INGEST_SNAPSHOTS) and
#                  tx_tceq_complaints_livestock (TCEQ's complaints about animal production operations handled by its
#                  water programs, since 2000: farm waste complaints, and TCEQ's record where its own words find
#                  the release; the count and the rows, paged, once a day;
#                  event tx-tceq-complaints-livestock; state data/build/tx-tceq-complaints-livestock-state.json) and
#                  tx_tceq_spills_farm (TCEQ's emergency response spill records since 2000 whose material or account
#                  names manure or other livestock waste: farm waste releases; the count and the rows, paged, once a
#                  day; event tx-tceq-spills-farm; state data/build/tx-tceq-spills-farm-state.json)
#                  Utah: the generic ArcGIS blocks ut-deq-environmental-incidents (DEQ's spill hotline log since 1991:
#                  the sewage rows by a title rule, dated to the day of discovery, the public's reports marked;
#                  ingest/ut_transforms.py) and ut-dwq-recreational-advisories (DWQ's map of bloom and E. coli
#                  advisories), and echo_sewer_overflow_events (EPA's overflow tables, UT permits)
#                  Oregon: or_bes_news (Portland Environmental Services' CSO and sewage advisories: the news RSS and
#                  each advisory's page, the City's 48-hour window), or_deq_oers_spills (DEQ's OERS spills 2013 to
#                  March 2025, the sewage rows as a frozen archive: the layer's metadata each run, the rows only when
#                  DEQ edits it), or_deq_oers_spills_farm (DEQ's OERS spill archive, the incidents of manure or another
#                  livestock waste: farm waste releases and complaints; the metadata once a day, the whole layer only
#                  when DEQ edits it, 9 requests; event or-deq-oers-spills-farm; state
#                  data/build/or-deq-oers-spills-farm-state.json), or_oha_beaches (OHA's beach conditions table, a snapshot: ADVISORY and SEWAGE, in
#                  season) and the generic ArcGIS block or-oha-hab-advisories (OHA's bloom advisories and
#                  precautions; ingest/or_transforms.py)
#                  Tennessee: the generic CSV block tn-tdec-events-report (TDEC's Events Report, an APEX table of
#                  every overflow, release and bypass since 2020: dates only, county, city and street, no water; the
#                  session step opens the page first; ingest/tn_transforms.py) and the generic ArcGIS block
#                  tn-tdec-hab-advisory-status (TDEC's HAB advisories, advisory fields only), and
#                  tn_tdec_posted_streams (TDEC's posted-streams PDF: standing water-contact advisories, read daily) and
#                  tn_kub_sso_log (Knoxville Utilities Board's overflow log by month: date, time, street, gallons; no
#                  water, listed in Knox County; TDEC's copy of the same overflow is kept) and
#                  tn_memphis_cd_quarterly (the City of Memphis's consent-decree quarterly SSO reports: date, time,
#                  street, gallons, duration and the stream named, if any; the index hourly, --backfill from 2023) and
#                  tn_tdec_complaints_animal_waste (TDEC's DWR Complaints filed under "Ag / Animal Waste": farm waste
#                  complaints; once a day the report page with its row search and that search's CSV, the last three
#                  months, and every complaint since 2009 in the first run and once a week; each complaint's page
#                  once, and again when its status changes, the history in the first run or two; event
#                  tn-tdec-complaints-animal-waste; state
#                  data/build/tn-tdec-complaints-animal-waste-state.json)
#                  Ohio: oh_sso_annual (operator-posted SSO tables and consent-decree history; indexes daily, documents weekly,
#                  both with conditional requests, parsed again only when changed; a 420 s run budget and a 120 s limit
#                  per document, the PDF library in a child process; what is left is read in the next run),
#                  oh_euclid_cso (hourly station history), oh_defiance_cso (daily recent exports;
#                  --backfill FIRST_YEAR LAST_YEAR for a resumable annual history read), oh_sandusky_cso
#                  (hourly alerts and weekly annual notices), oh_msdgc_cso (MSDGC public Power BI state snapshots, suspected CSO events; runs after
#                  other feeds to link dated copies), oh_neorsd_cso (NEORSD's CSO alerts layers: each outfall's last wet- and dry-weather overflow,
#                  snapshotted hourly into dated records, metered or modelled), oh_akron_cso (Akron's overflow status
#                  layer: status 1 opens, 0 ends at the poll), oh_columbus_overflows (Columbus's overflow events table
#                  since 2002, day precision), oh_bowling_green_cso (Bowling Green's CSO events table), oh_clyde_cso
#                  (Clyde's yearly CSO report tables), oh_lakewood_cso (Lakewood's CSO alerts cards, snapshotted hourly
#                  into dated records; no backfill), oh_willard_cso (Willard's initial and supplemental CSO notices, one
#                  record per overflow; no backfill), oh_fremont_cso and oh_avon_lake_cso (Fremont's and Avon Lake's
#                  notice PDFs through oh_cso_pdf_notices: new PDFs only; no backfill), oh_epa_spills (Ohio EPA's spills layer, the human sewage, sewage
#                  sludge and waste water rows: supplementary, day precision, no end), oh_epa_spills_manure (Ohio EPA's spill cases with a manure product
#                  in the same layers: farm waste releases, one record per case; layer 0 each run and layer 1 once a day, three
#                  requests each; state data/build/oh-epa-spills-manure-state.json) and oh_odh_beachguard (ODH BeachGuard's
#                  current bacteria and algal-bloom advisories)
#                  Minnesota: mn_mces_spill_notices (the Metropolitan Council's spill pages: the day it responded, its signs as
#                  its window), the generic ArcGIS block mn-wlssd-overflows (Resource Renew's overflow points; ingest/mn_transforms.py)
#                  and echo_sewer_overflow_events (EPA's overflow tables, MN permits: the Bois Forte report)
#                  and mn_mpca_incidents (MPCA's incident records from the Feedlots program or with manure: farm
#                  waste releases; the incident workbook's Last-Modified once a day, the workbook when it changes;
#                  event mn-mpca-incidents-farm; state data/build/mn-mpca-incidents-farm-state.json)
#                  North Dakota: nd_deq_hab_listings (DEQ's bloom advisories and warnings PDF) and nd_deq_eir_legacy (DEQ's
#                  incident archive 1975-2020, the sewage rows, re-read every 30 days); HazConnect is a bot wall (register)
#                  Missouri: mo_kc_water_news (KC Water's overflow news posts through the site search's RSS feed; the
#                  first two pages each run, `--backfill` for the 2016- archive), mo_msd_alerts (MSD Project Clear's own
#                  overflow alerts and releases through its WordPress API; `--backfill` for 2013-) and mo_dnr_concerns
#                  (DNR's monthly Water Pollution Control concern reports, the sewer overflow concerns with the allegation
#                  filter; each PDF read once), mo_dnr_hab (DNR's public HAB map layer: the waters it shows with a
#                  bloom present or closed, standing advisories dated to the reads) and mo_dnr_merlin (DNR's
#                  environmental incident search, material Water Pollutant-Animal Waste: farm waste releases; the
#                  search each run, then each new or changed incident's page and each page again daily to 30
#                  days after its report and weekly to 180 days, at most 20 a run; event
#                  mo-dnr-merlin-animal-waste; state data/build/mo-dnr-merlin-animal-waste-state.json);
#                  data/outfalls-mo.json is DNR's outfall layer (scripts/mo_outfall_layer.py)
#                  Kansas: ks_leavenworth_sso (Leavenworth's Sanitary Sewer Overflow Transparency Reports: the index, the
#                  last two years' pages and new overflow pages; `--backfill` for 2020-), ks_kdhe_stream_advisories (KDHE's
#                  news flash feed: stream advisories issued and rescinded; the feed holds about a month), ks_kdhe_hab
#                  (KDHE's HAB status layer, lakes under a Hazard, Warning or Watch, dated to the polls) and
#                  ks_kdhe_spills_farm (KDHE's reported spills whose material or KDHE's text names livestock waste: farm
#                  waste releases; the layer's candidate rows once a day in two parts, 4 requests; event
#                  ks-kdhe-spills-farm; state data/build/ks-kdhe-spills-farm-state.json); Mountain time in
#                  Sherman, Wallace, Greeley and Hamilton counties (pipeline/zones.py kansas_zone)
#                  Arkansas: ar_deq_overflow_incidents (DEQ's Reported Noncompliance Incident Data, an HTML form
#                  search read by start-day window, each window's count checked: every SSO, bypass, upset and
#                  unpermitted discharge since 2025, day precision; ingest/ar_transforms.py), the generic JSON block
#                  ar-deq-hab-advisories (DEQ's bloom advisories with the days posted and lifted),
#                  ar_adh_swim_beaches (the Department of Health's closed swim beaches, a standing list),
#                  ar_deq_complaints_livestock (DEQ's SEEK complaints: the water pollution complaints whose description
#                  names livestock waste at a water, as farm waste complaints; the newest page once a day, every page
#                  once a week; event ar-deq-complaints-livestock; state data/build/ar-deq-complaints-livestock-state.json)
#                  and ar_deq_complaints_livestock_legacy (DEQ's older complaint search, to Oct. 22, 2024: the same
#                  rule by farm word and year from 2000, the division's investigation text deciding an agency record;
#                  the whole history in the first run or two, 25 minutes a run, then one year a run; event
#                  ar-deq-complaints-livestock-legacy; state data/build/ar-deq-complaints-livestock-legacy-state.json)
#                  Wisconsin: wi_mmsd_storm_updates (the Milwaukee Metropolitan Sewerage District's Storm Update posts:
#                  the overflows it reports to the DNR, dated by the post, two list pages a run; the DNR publishes none)
#                  and wi_dnr_beach_health (DNR's Beach Health map layer: the advisories and closures in effect, algae
#                  as blooms, dated by the Department's Date of Advisory; state data/build/wi-dnr-beach-health-state.json)
#                  and wi_dnr_spills (DNR's spill records of manure: farm waste releases; the BRRTS bulk file's page once
#                  a day and the quarterly ZIP when it changes, the open spill list each run, then up to 30 activity
#                  pages a run, newest first; events wi-dnr-brrts-manure-spills and wi-dnr-open-spills-manure; state
#                  data/build/wi-dnr-spills-state.json)
#                  Delaware: de_dnrec_derns (DNREC's DERNS Recent Releases: the sewage and sanitary-wastewater
#                  releases by rule, a few detail pages a run; state data/build/de-dnrec-derns-state.json) and
#                  de_dnrec_recwater (DNREC's beach advisory history on data.delaware.gov and the FirstMap stations)
#                  South Carolina: sc_des_overflows (DES's ePermitting overflow list: every completed report since
#                  2022, the whole list in one request a run; state data/build/sc-des-overflow-list-state.json),
#                  sc_florence_sso (the City of Florence's sewer overflow notices),
#                  sc_des_advisories (DES's beach station layer, long-term and short-term advisories, and its bloom
#                  delineations and watch table, polled; state data/build/sc-des-advisories-state.json)
#                  Indiana: in_echo_cso_monthly (EPA's discharge monitoring reports: each combined sewer outfall's
#                  monthly events, hours and million gallons, month precision; a compact weekly cache in data/build,
#                  at most 120 requests a run), echo_sewer_overflow_events (EPA's overflow tables, IN permits; Eastern or
#                  Central time by the event's county, data/reference/in-central-time-counties.json) and the generic
#                  ArcGIS block in-idem-cyanobacteria (IDEM's beach samples with IDEM's advisory level; ingest/
#                  in_transforms.py); IDEM's outfall layer is data/outfalls-in.json (scripts/build_in_outfalls.py)
#                  in_evansville_releases (EWSU SSO/CSSR history: source IDs, gallons, cause, minute start/end,
#                  affected water; Central time, full history checked against yearly windows; CSO status separate),
#                  in_idem_spills (IDEM's two spill log workbooks, the rows naming manure or livestock waste: farm
#                  waste releases; each workbook's Last-Modified once a day, a workbook when it changes; event
#                  in-idem-spills-farm; state data/build/in-idem-spills-farm-state.json).
#                  West Virginia: wv_echo_cso_monthly (EPA's monthly DMRs at combined sewer outlets: two permits report flow
#                  at an outlet; month precision; a weekly cache in data/build) and wv_dep_hab_advisories (DEP's algal bloom
#                  advisory map, three layers, poll-dated); outlets from DEP's layer (data/outfalls-wv.json, built by hand with
#                  scripts/build_wv_outfalls.py --fetch)
#                  The National Response Center: fed_nrc (its annual workbooks, the sewage and wastewater reports)
#                  and fed_nrc_farm_waste (the same workbooks' reports that name manure or another livestock waste,
#                  from 2000: callers' reports of farm waste releases; sorted order matters: it runs after fed_nrc and
#                  reads that run's saved copy of a year with no request, else the year from the host; every year
#                  in its first run, then the current year after 8 days and the others after 30; event
#                  fed-nrc-farm-waste; state data/build/fed-nrc-farm-waste-state.json)
#                  EPA's per-state DMR files: echo_dmr_cso_states (Ohio, Kentucky, Illinois, Tennessee, Kansas, Georgia and
#                  Massachusetts beyond Springfield, Holyoke and Chicopee: each combined sewer outfall's monthly figures
#                  from EPA's state DMR ZIP per fiscal year, month precision, through in_echo_cso_monthly; HEAD each
#                  run, download when changed, a cache in data/build; `--backfill` once lifts the download budget)
#                  EPA's farm permits: us_epa_icis_farm_sev (the single-event violations of EPA's ICIS-NPDES national
#                  download at the farm permit set of operations/farm_permits.py that the recording agency entered under
#                  a discharge code: farm waste releases, one record per permit and day since 2000; the archive's
#                  directory once in 5.5 hours, the members when the archive changes, weekly, about 12 range requests
#                  and 200 MB; event us-epa-icis-farm-sev; state data/build/us-epa-icis-farm-sev-state.json), with
#                  us_epa_icis_farm_sev_link in INGEST_SNAPSHOTS after the feeds (a record at a permit and day that
#                  EGLE's mi_egle_nsite_cafo_compliance holds is tied to EGLE's record; no network reads)
#                  Louisiana: la_baton_rouge_quarterly (Baton Rouge's consent-decree quarterly reports, Part D collection-
#                  system tables read with pypdf; a report used only when its rows match its own summary; each report once)
#                  Nevada: nv_state_parks_hab (the state parks' HAB Advisory page: Watch, Warning and Danger bloom
#                  advisories at waters in state parks, from the first read that lists them; no sewage feed exists) and
#                  nv_ose_hab_list (the Office of State Epidemiology's statewide bloom list: each advisory from the date
#                  the Office gives; a water with no record listed with its place; one the parks carry shown once)
#                  Oklahoma: ok_nps_chickasaw_bacteria (the National Park Service's E. coli table for Chickasaw
#                  National Recreation Area: a result over the posted threshold is a sample caution, never an
#                  advisory; no sewage feed exists)
#                  Puerto Rico: echo_sewer_overflow_events (EPA's overflow tables, PR permits: PRASA's reports, the only dated record;
#                  Atlantic Standard Time all year) and pr_drna_beaches (DRNA's weekly beach notices, WordPress JSON: the beaches over the
#                  enterococci value, one advisory per run of notices; its state file data/build/pr-drna-beach-notices-state.json)
#                  Colorado: co_cdphe_toxic_algae (CDPHE's toxic algae conditions by water: algal-bloom advisories)
#                  and co_official_notices (a reviewed set of official notices: CPW's John Martin advisory after the
#                  Pueblo spill, NPS's Blue Mesa release, Barr Lake's red alert; the state publishes no spill list)
#                  Montana: mt_deq_hab_map (DEQ's harmful algal bloom map layer: bloom advisories with DEQ's issue
#                  and lift dates; the state publishes no overflow list) and mt_deq_pir_reading_room (DEQ's complaint
#                  export as released to records requests and posted in the state's public records reading room, the
#                  complaints about manure or other livestock waste since 2000: farm waste complaints; the room's search
#                  once a day, the newest export when one is posted; event mt-deq-pir-reading-room; state
#                  data/build/mt-deq-pir-reading-room-state.json)
#                  Wyoming: wy_deq_hcb_bulletins (WDEQ's HCB bulletin topic, RSS: bloom and toxin advisories with the
#                  date issued, ended by a lift bulletin or by a later table that no longer lists them) and
#                  wy_deq_spills (DEQ's public spill list, CSV: the sewage rows by rule, the whole list read at most
#                  once in 20 hours; state data/build/wy-deq-spill-list-state.json)
#                  Iowa: ia_dnr_focomp (DNR's Field Office Compliance incoming bypass reports of the 105 major municipal
#                  facilities, one page per report, 20 facility and 60 report pages a run; state data/build/ia-dnr-focomp-
#                  state.json), ia_dnr_focomp_spills (DNR's Field Office Compliance spill records of manure and poultry
#                  litter: farm waste releases; the spill search each run, then each new spill's page and each open
#                  spill's again, 30 pages a run (33 requests) until its history is read, then also the pages
#                  ia_dnr_focomp (run just before it) leaves unused;
#                  state data/build/ia-dnr-focomp-spills-state.json), ia_fish_kills (DNR's Fish Kill Database: the kills
#                  whose cause is animal waste, as farm waste releases; the list once a day, then each new or changed
#                  event's page, 10 a run; a kill is the duplicate of the field office spill record with the same
#                  county, days and water, so it sorts after ia_dnr_focomp_spills and reads that run's events file;
#                  events ia-dnr-fish-kills-animal-waste; state data/build/ia-fish-kills-state.json),
#                  ia_waterloo_sso (the City of Waterloo's SSO and
#                  bypass notices) and ia_dnr_news (DNR's advisory-topic releases on municipal wastewater discharges)
#                  Idaho: id_deq_cyanohab (DEQ's CyanoHAB Risk Data Table with DHW's advisory points: Health Advisory
#                  as the authority's advisory, Watch and Alert as the site's caution; Pacific or Mountain time by
#                  county, 49 CFR 71.9; state data/build/id-deq-cyanohab-state.json); Idaho publishes no sewage report
#   make conditions  the nearest USGS gauge per water and its latest flow, level, temperature,
#                  turbidity and conductance, NWS flood stages, cold/turbid/high-flow flags
#                  (ingest/gauges.py -> data/build/conditions.json; readings refetched when older
#                  than 15 minutes); shown beside the status, never changing it
#   make rainfall  NOAA MRMS radar rainfall (one 1-hour and one 24-hour grid an hour, sampled at every
#                  outfall point; per-point identify only when the grid fails) and the NWS 24-hour
#                  forecast (each grid cell every 3 hours) at every CSO outfall (New England, NY, PA, MD,
#                  VA, DC)
#                  (ingest/rainfall.py -> data/build/rainfall.json, rainfall-history.json); feeds the
#                  "discharge likely; no report received" caution (docs/rain-likely.md)
#   make rain-history  each combined sewer operator's rain levels ("possible", "likely") from its own dated
#                  overflow reports against NOAA MRMS daily rain at its outfalls (build/rain_history.py ->
#                  data/build/rain-levels.json; the seed copy is data/rain-levels.json). make build runs it with
#                  --if-older-h 20, so the hourly refresh makes it a daily pass; at most 1500 point-service requests
#                  a run (--budget), the rest continue from the cache on the next run
#   make rain-thresholds  per-permittee rainfall thresholds from the MassDEP reports
#                  (build/rain_thresholds.py -> data/build/rain-thresholds.json; run by make build)
#   make rain-thresholds-radar  Georgia and Michigan operators' amounts from the radar on their discharge days
#                  (one-off, by hand, after the states' backfills: about 600 point-service requests ->
#                  data/rain-thresholds-radar.json, tracked in git and merged by make build)
#   make provisional-outfalls  places where operators' own reports put an overflow, for operators with no
#                  official outfall point (build/provisional_outfalls.py -> data/build/outfalls-reported.json;
#                  docs/national-outfalls.md): clustered per operator (50 m), superseded by a registry outfall
#                  within 100 m, receiving water by USGS NLDI + NHDPlus names (cached in
#                  data/build/provisional-outfalls-cache.json; 45 s / 150 requests a run, the rest next run;
#                  NLDI allows 3,600 requests an hour per address, shared with reaches and waters_from_nhd).
#                  Reports without a point are geolocated (build/report_geolocate.py: Census, OSM, EPA FRS) and
#                  language models read what rules cannot (build/llm_judge.py; answers cached; $0.25 a run here).
#                  After ingest, before reaches and status. Batches by hand (most reports first):
#                  cd pipeline && python -m build.provisional_outfalls --budget-s 1500 --max-requests 1000 \
#                    --geolocate --geo-budget-s 900 --llm -v
#   make reaches   trace new river outfalls downstream (NLDI + NHDPlus, cached 30 days) and refresh
#                  the gauge readings (USGS OGC API); first run takes about 45 minutes
#   make build     research fixtures + per-water status and hourly history (data/build/)
#   make export    write out/ for the site
#   make charts    chart series (build/charts.py)
#   make obl-sync  openboatlaunch's changed-since check (ingest/obl_changes.py: its API, key in OBL_API_KEY)
#   make refresh   obl-sync, ingest, provisional outfalls, reaches, build, charts, export (REFRESH_STAGES; stops at
#                  the first that fails). Every feed, extra and stage prints "timing: NAME SECONDS s"
#                  (scripts/timed.sh; TIMINGS_FILE collects them, scripts/refresh-data.sh prints the longest at the end)
#   make tally     docs/source-tally.md: every information source by state, what we collect, what we do not and
#                  what would unlock it (scripts/gen_source_tally.py; reads out/ and data/, writes only the doc;
#                  scripts/refresh.sh runs it after the export)
#   make test      pipeline tests
# Research fixture events are off by default. FIXTURES=1 builds and includes them (--fixtures); the
# export then also needs DWW_ALLOW_FIXTURES=1 in the environment, so out/ never carries them by accident.
# NHDES=1 includes events files marked distribution_discouraged (--include-nhdes; owner's call pending).
# Until `make setup` has run, the openboatlaunch venv next door is used; `make test` uses it too
# while pipeline/.venv has no pytest (`make setup` installs it).

.PHONY: setup obl-sync ingest waters-nhd conditions rainfall rain-history rain-thresholds rain-thresholds-radar provisional-outfalls reaches fixtures build charts export refresh tally test

VENV_PY := $(abspath pipeline/.venv/bin/python)
OBL_PY := $(abspath ../openboatlaunch/pipeline/.venv/bin/python)
PYTHON ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),$(OBL_PY))
PY = cd pipeline && $(PYTHON)
TIMED = sh $(abspath scripts/timed.sh)
# every feed of the ingest loops runs under a wall-clock cap (scripts/timed.sh --cap): past it the feed is stopped,
# logged "(exit 124, stopped at the cap)" and counted as failed, its previous events file kept whole, and the refresh
# goes on. One feed's own cap: FEED_CAP_<name> in the environment (FEED_CAP_ingest_fl_doh_beaches=900; 0 is none);
# a --backfill run has none.
FEED_CAP_S ?= 600
# Georgia's complaint reader stops reading at 25 minutes (ga_epd_cts_animal_operations.RUN_WALL_S) while it reads the
# whole history from 2000 in its first run or two; its cap is that limit and a minute, so it ends on its own and writes
# its file (it saves its state after every page in any case)
export FEED_CAP_ingest_ga_epd_cts_animal_operations ?= 1560
# New York's farm spill reader asks DEC's spills search for each spill's detail and stops asking at 25 minutes
# (ny_dec_spills_app.WALL_S) while it reads the whole backlog in its first run or two; its cap is that limit with
# room for the dataset's own read, so the reader ends on its own and writes its file
export FEED_CAP_ingest_ny_dec_spills_farm ?= 1680
# DEQ's older Arkansas complaint search reads its whole history in its first runs, 25 minutes a run (its own limit,
# ingest/ar_deq_complaints_livestock_legacy.py WALL_S), each query saved as it is read; then a few minutes a run
export FEED_CAP_ingest_ar_deq_complaints_livestock_legacy ?= 1560
# Montana's complaint export reader stops at 25 minutes (ingest/mt_deq_pir_reading_room.py RUN_LIMIT_S), each answer
# allowed what is left of that limit; its cap is that limit and a minute, so a slow answer ends the reader on its own
export FEED_CAP_ingest_mt_deq_pir_reading_room ?= 1560
# EGLE's MiEnviro farm violations read takes about two minutes once a day; a run stops asking at 25 minutes
# (mi_egle_nsite_cafo_compliance.RUN_LIMIT_S), so its cap is that limit and a minute: a slow day ends on the reader's
# own limit and writes its file
export FEED_CAP_ingest_mi_egle_nsite_cafo_compliance ?= 1560
# The National Response Center's farm waste reader starts no annual workbook after 25 minutes
# (fed_nrc_farm_waste.RUN_LIMIT_S, less two minutes kept for the last workbook) while it reads the years from 2000 in
# its first run; its cap is that limit with room for the last workbook's read, so it ends on its own and writes its file
export FEED_CAP_ingest_fed_nrc_farm_waste ?= 1680
# TDEC's farm complaint reader reads each complaint's page once, one a minute and at most ten a run (about ten
# minutes), the history's 768 pages in about 77 hourly runs; it asks no page whose minute would end after 22 minutes,
# each page's requests waiting at most 10 s to connect and 15 s to read, and folds nothing after 25
# (tn_tdec_complaints_animal_waste.PAGE_EVERY_S, PAGES_PER_RUN, PAGES_WALL_S, PAGE_TIMEOUT, RUN_WALL_S), saving its
# state each minute, so its cap is that limit and a minute
export FEED_CAP_ingest_tn_tdec_complaints_animal_waste ?= 1560
# EPA's farm violation reader reads about 200 MB of EPA's archive in about 12 ranges when the archive changes (37 s
# on 2026-12-25) and starts no range after 25 minutes (us_epa_icis_farm_sev.RUN_LIMIT_S); its cap is that
# limit with room for the last range, so a slow host ends the reader on its own limit and it writes its file
export FEED_CAP_ingest_us_epa_icis_farm_sev ?= 1680
# MDE's inspection report reader opens each new inspection's document list and report, one request a second, and
# starts no request after 24 minutes (md_mde_afo_inspections.DOCS_WALL_S; an answer still arriving two minutes later is
# dropped), saving its state each minute, while it reads the history's lists and reports in its first two runs; its
# cap leaves room for the last answer and the reading of the saved reports, so it ends on its own and writes its file
export FEED_CAP_ingest_md_mde_afo_inspections ?= 1680
TIMED_FEED = $(TIMED) --cap $(FEED_CAP_S)

FIXTURES ?= 0
FIXTURE_FLAG = $(if $(filter 1 yes true,$(FIXTURES)),--fixtures,) $(if $(filter 1 yes true,$(NHDES)),--include-nhdes,)
INGEST_SKIP ?= outfalls waters_extra waters_from_nhd   # waters_from_nhd runs as waters-nhd (INGEST_EXTRA), with a budget
INGEST_PRE = nj_outfalls             # registries the feeds join (not feeds), run before them
# tn_tdec_complaints_animal_waste runs first among the snapshots, so after the generic feeds (2026-12-28): its host
# is the one TDEC's sewage Events Report (generic block tn-tdec-events-report) is read from, and a challenge met by
# its requests bars the host for the rest of the run, so the Events Report is read before it; its complaint pages are
# read last, by tn_tdec_complaint_pages_step, at the pace the source file sets
INGEST_SNAPSHOTS = tn_tdec_complaints_animal_waste ca_caloes ca_esmr_link nj_cso_likely tx_houston_tceq_link ca_local_beach_link ca_county_beach_link pa_dcnr_link fed_beacon_beach_link oh_msdgc_cso pa_echo_violations pa_dep_link fed_nrc_link ca_sewage_link us_epa_icis_farm_sev_link tn_tdec_complaint_pages_step   # snapshots read by build/ and links across feeds (not feeds), run after them
# PA ECHO checks its archive validators hourly, then links after PWD, ALCOSAN and Erie have refreshed.
INGEST_EXTRA = waters-nhd conditions rainfall   # not feeds (no events file), run after them
# the NHD receiving-water build in the hourly run: new targets from this hour's reports, within a time budget (it stops
# before a request, writes what it built merged into data/waters-nhd.json, and the next run resumes from data/raw's
# cache). Without the budget, a runner with no data/raw cache asked NHDPlus for every target (about 7,000 requests)
# and passed the workflow's 55-minute limit. --wall-s bounds the whole target, loading and writing included (run
# 41788856038 took 11 minutes with --budget-s 300: the OSM fallback, its mirror check and the placement check over every
# event came on top): NHDPlus and the other places of a name share WATERS_NHD_BUDGET_S of requests, the OSM fallback
# (its mirror check included) gets what is left of the wall less 60 s kept for the hand records, the placement check
# and the write. The last line gives the seconds per phase.
WATERS_NHD_BUDGET_S ?= 150
WATERS_NHD_WALL_S ?= 300
INGEST_MODULES = $(sort $(basename $(notdir $(shell grep -l '__name__ == .__main__.' pipeline/ingest/*.py 2>/dev/null | xargs grep -L 'not a feed' 2>/dev/null))))
# Feed cadence (pipeline/cadence.py): a feed whose name starts with the code of a state not in data/rules.json
# live_states (al_adem_sso, tx-glo-beach-watch) runs on a daily pass, not hourly: its records are neither coloured nor
# exported until the state goes live, and the switch in live_states makes it hourly with no other edit. The last good
# run of each is in data/build/feed-cadence.json; FEEDS_ALL=1 runs every feed. A cadence check that fails or
# answers without its "cadence:ok" mark runs every feed (ALL): a feed is never skipped by accident.
CADENCE_DUE = due=" $$(cd pipeline && $(PYTHON) -m cadence due $(1)) "; case "$$due" in *" cadence:ok "*) ;; *) due=" ALL " ;; esac;
CADENCE_GATE = case "$$due" in *" ALL "*|*" $(1) "*) d= ;; *" $(1):daily "*) d=daily ;; \
	  *) echo "== $(1): a state not yet live; on its daily pass (data/build/feed-cadence.json)"; continue ;; esac;
CADENCE_RAN = { [ -z "$$d" ] || (cd pipeline && $(PYTHON) -m cadence ran $(1)) || true; }

setup:
	cd pipeline && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest

ingest:
	@$(call CADENCE_DUE,$(addprefix ingest.,$(INGEST_PRE) $(filter-out $(INGEST_SKIP) $(INGEST_PRE) $(INGEST_SNAPSHOTS),$(INGEST_MODULES)))) \
	for m in $(INGEST_PRE) $(filter-out $(INGEST_SKIP) $(INGEST_PRE) $(INGEST_SNAPSHOTS),$(INGEST_MODULES)); do \
	  $(call CADENCE_GATE,ingest.$$m) \
	  echo "== ingest.$$m"; \
	  (cd pipeline && $(TIMED_FEED) ingest.$$m $(PYTHON) -m ingest.$$m) && $(call CADENCE_RAN,ingest.$$m) || echo "!! ingest.$$m failed (exit $$?)"; \
	done
	@ids=$$(cd pipeline && $(PYTHON) -m ingest.generic --list) || echo "!! ingest.generic --list reported problems (exit $$?)"; \
	$(call CADENCE_DUE,$$(for g in $$ids; do printf 'generic.%s ' "$$g"; done)) \
	for g in $$ids; do \
	  $(call CADENCE_GATE,generic.$$g) \
	  echo "== ingest.generic $$g"; \
	  (cd pipeline && $(TIMED_FEED) generic.$$g $(PYTHON) -m ingest.generic $$g) && $(call CADENCE_RAN,generic.$$g) || echo "!! ingest.generic $$g failed (exit $$?)"; \
	done
	@for m in $(INGEST_SNAPSHOTS); do \
	  echo "== ingest.$$m"; \
	  (cd pipeline && $(TIMED_FEED) ingest.$$m $(PYTHON) -m ingest.$$m) || echo "!! ingest.$$m failed (exit $$?)"; \
	done
	@for t in $(INGEST_EXTRA); do \
	  echo "== $$t"; \
	  $(TIMED) $$t $(MAKE) --no-print-directory $$t || echo "!! $$t failed (exit $$?)"; \
	done

waters-nhd:         ## receiving-water records from NHDPlus for new targets (ingest/waters_from_nhd.py), budgeted
	$(PY) -m ingest.waters_from_nhd --budget-s $(WATERS_NHD_BUDGET_S) --wall-s $(WATERS_NHD_WALL_S)

conditions:
	$(PY) -m ingest.gauges

rainfall:
	$(PY) -m ingest.rainfall

rain-history:
	$(PY) -m build.rain_history

rain-thresholds:
	$(PY) -m build.rain_thresholds

rain-thresholds-radar:
	$(PY) -m build.rain_thresholds --radar MI GA

obl-sync:           ## openboatlaunch's hourly changed-since check (ingest/obl_changes.py; never fails the run)
	$(PY) -m ingest.obl_changes || echo "!! openboatlaunch changes check failed; the run goes on with the folder as restored"

provisional-outfalls:   ## provisional outfalls from the reports (a failure keeps the previous file)
	$(PY) -m build.provisional_outfalls --geolocate --geo-budget-s 30 --llm --llm-cap-usd 0.25 --llm-budget-s 60 || echo "!! provisional outfalls failed; the previous data/build/outfalls-reported.json stays"

reaches:
	$(PY) -m build.reaches

fixtures:
	$(PY) -m build.fixtures

build: $(if $(filter 1 yes true,$(FIXTURES)),fixtures,)
	cd pipeline && $(TIMED) rain-history $(PYTHON) -m build.rain_history --if-older-h 20 --budget 200 || echo "!! rain history failed; the previous file stays"
	cd pipeline && $(TIMED) rain-thresholds $(PYTHON) -m build.rain_thresholds || echo "!! rain thresholds failed; the previous file stays"
	cd pipeline && $(TIMED) rain-sso $(PYTHON) -m build.rain_sso --if-older-h 20 --budget 200 || echo "!! separate sewer rain levels failed; the previous file stays"
	cd pipeline && $(TIMED) status $(PYTHON) -m build.status $(FIXTURE_FLAG) --live-only

charts:             ## per-water, per-discharger and per-state chart series (after build, before export)
	$(PY) -m build.charts

export:
	$(PY) -m export.build $(FIXTURE_FLAG)

REFRESH_STAGES = obl-sync ingest provisional-outfalls reaches build charts export
refresh:
	@for t in $(REFRESH_STAGES); do \
	  $(TIMED) stage.$$t $(MAKE) --no-print-directory $$t || exit 1; \
	done

tally:              ## docs/source-tally.md from the checklist, the registry, out/ and the water files (after export)
	$(PYTHON) scripts/gen_source_tally.py

TEST_PY = $(shell $(PYTHON) -c "import pytest" >/dev/null 2>&1 && echo $(PYTHON) || echo $(OBL_PY))

test:
	cd pipeline && $(TEST_PY) -m pytest tests -q
