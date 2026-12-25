"""Iowa DNR Field Office Compliance (FOCOMP): the spill records whose material is manure or poultry litter, as reported
farm waste releases -> data/build/events/ia-dnr-focomp-spills.json.

Source
  https://programs.iowadnr.gov/focomp/ (registry ia-dnr-focomp-spills): Iowa DNR's public Field Office Compliance
  application, which "tracks the major actions of FO staff since approximately 2009" (rows from 2000 on are carried
  in). A field office logs each spill reported to it (by the operator or the manure applicator under 567 IAC 65 and
  Iowa Code 455B.386, by a sheriff, a fire department, an anonymous caller or DNR's own staff) as a spill record: one
  page per record (/focomp/Detail/Spill?staffActionId=<id>&stFacID=<site>, stFacID absent when no site is tied), a
  read-only form. No sign-in.

Listing (the spill search; established 2026-12-21)
  GET /focomp/Search/Spills gives the session cookie and the form's hidden __RequestVerificationToken; POST
  /focomp/Search/SpillSearch with that token in the header XSRF-TOKEN (the header RequestVerificationToken answers
  400), the header X-Requested-With: XMLHttpRequest, and the form body MaterialId=<id>&Status=&TransferredToCS=false&
  IsTransportation=false&IsFishKill=false&IsContinuesRelease=false (a false checkbox means "not filtered"). The search
  does filter by material: every row it returns lists that material among its materials. The answer is one HTML table
  with every match, no paging (1,091 manure spills received 2000-02-28 to 2026-12-05, 3.7 MB, on 2026-12-21);
  ReceivedDateStart=MM/DD/YYYY shortens it. The page's Excel export leaves out the open spills and is not used.
  Materials read (MATERIALS): Manure (3869) and Poultry litter (4148). One GET and one POST per material a run: the
  whole history when the last whole listing is FULL_LIST_H hours old or more, else the spills received in the last
  RECENT_DAYS days. A spill a whole listing no longer shows keeps its record (raw._unlisted_since).

Pages read (the budget)
  Each new spill's page is read once, each open spill's again every REREAD_H hours, and a closed spill's again when
  its listing row changes (status, completed date, materials, quantities). Pages a run: HISTORY_BUDGET (90)
  while the backlog remains (a spill received more than NEW_DAYS days ago that was never read, or one saved under an
  older FIELDS_VERSION: backlog_left), else PAGE_BUDGET (30); never more, whatever the queue holds (--budget may lower
  it). Within the budget, four queues as in the field-office bypass
  reader (ingest/ia_dnr_focomp.py, same host), with its retry and backoff helpers and shares: failed re-reads after
  their backoff (retry_wait_h; at most RETRY_SHARE of the budget, at most MAX_READ_FAILURES times, then kept as saved
  and listed in meta.not_reread), new spills received in the last NEW_DAYS days (newest first), open or changed spills
  due a re-read (the longest unread first), and the backlog, which keeps at least BACKLOG_SHARE of the budget: the
  spills saved under an older FIELDS_VERSION, then the history from BACKFILL_FROM, newest first. A page never read that fails MAX_READ_FAILURES times is unread_failing: tried again
  once in SLOW_RETRY_H hours, last, and listed in meta.unread_failing. A run stops reading pages after WALL_S seconds.
  Failed reads: a page whose expected structure is missing or cannot be read in its expected form (a control of the
  form, a material line's or a staff note's control: an input without its value, a select without its options) is a
  failed read, never an empty success; so is a listing whose results table is not complete (its head, its body and
  the table closed), a spill link the rows do not account for, or a listing that holds fewer than half the spills
  already saved for the same search (check_listing_size). The saved record and its notes stay, a failed listing marks
  no spill unlisted, the failure is counted in meta (pages_failed, listing_failed, errors) and the feed's health is
  false until the page or the listing reads again: a failed re-read waiting for its retry and an unread_failing page
  keep it marked in every run until they are read. A re-read never replaces a readable date with an unreadable or
  empty one, a manure line with none, the staff notes with fewer, or an incident statement or a site with none; and a
  site control (name, address, city, county, state) that comes back empty or unreadable, or a header mark that cannot
  be read, keeps the earlier read's value, listed in the saved fields' kept_fields with the reason (keep_saved_site).
  A control that reads a new value is taken.
  Saved reads: each spill's saved fields carry FIELDS_VERSION; a spill saved under an older one (version 1, before the
  site's state was kept) is read once more at the head of the backlog's share, and keeps its saved fields until that
  read succeeds. The animal and the drain words are derived from the saved fields at every run, with no page
  read.
  Cost in requests (meta.requests counts every request attempted: a failed one, each redirect hop of a listing POST,
  followed here, and the transport's further requests for a GET, its redirect hops and proxy tiers included): a run's
  baseline, before any retry or redirect, is 3 listing requests (one GET, one POST per material) and up to 90 page
  requests while the backlog remains, 93 in all (1,037 spill pages unread on 2026-12-21, after the new and open
  spills each run reads first: about 12 hourly runs to read the history; at the one-second pause and about a second
  a page, 90 pages take about three minutes, inside WALL_S); a normal run after that makes 3 listing requests and up
  to 30 page requests, in practice the pages of new and open spills (about 10), and once a day the whole listing
  (3.7 MB) instead of the last 120 days.

Records (one per spill record, source_record_id the staffActionId; event_id ia-dnr-focomp-spills:<staffActionId>)
  - event_type farm_release; the record is kept when an active material line is Manure or Poultry litter (by material
    id), else not (counted in meta.not_animal_waste). A spill with several materials (manure and diesel, silage or a
    second manure line) is one record: `material` lists every active line as written ("Manure; Hydraulic Fluid"), the
    farm block and the volume describe every active manure and poultry litter line (Water reached, the last
    paragraph), and raw.materials keeps every line with its medium, quantity and unit.
  - Times (America/Chicago, the field office's clock; raw.time_zone): started_at the Discovered date and time (minute
    precision; with no time, time_precision "day" and the day's start, 00:00, which marks the day only),
    reported_at the Received date and time; a discovery after the receipt is kept as given (raw.started_basis
    "discovered"). A clock the spring change
    skips (2:30 on the second Sunday of March) keeps the standard offset as typed; a clock the fall change repeats
    (1:30 on the first Sunday of November) is read as the first one. No end: the page has no end field and a closed
    case is not the end of a release (raw.closed, raw.completed_date keep DNR's case state). status
    "ongoing" when the field office checked "Continuous Release" (IsContinuesRelease), else "unknown".
  - Point: SpillLocation latitude and longitude as given (coord_source source); the page does not say whether the
    point is the spill's or the farm's (raw.point_basis). Address, township, PLSS section and HUC-12 in raw.
  - Volume: volume_gal the farm lines' quantity when their unit is gal and it is above zero; volume_text the quantity
    in words for gal, lbs, ton and qt; a quantity of 0.00 or blank is not given. estimate_flag unknown (the page does
    not say whether the quantity is an estimate).
  - authority Iowa DNR; source_url the spill's page.
  - farm block: record_kind agency_record. A spill record is the field office's own log of a release reported to it
    and, for most, investigated: that holds for a report from DNR staff (IsDNRObserver), a record that names no
    responsible party, and most reports from a caller (the caller is usually the farm or its hauler; the IsAnonymous
    box is checked on many of the farms' own reports). A report that came from someone else (log_account: the
    incident statement opens on a third party's report, "Anonymous caller reported ...", "A citizen called ...", "FO 1
    was contacted concerning a complaint ...", or says so later, "Caller's husband witnessed the incident", or opens
    on an official's, "DOT road crew observed ...", "Complaint was received from the ... Sheriffs office") is read for
    water on the field office's own words only: the report as it came in (raw.report_as_received), an official's
    account told later ("According to reports from a County Sheriff's Deputy ...") and a medium coded on it are out of
    the reading ([185613], [191958], [71816]). Such a record stays the field office's record where the field office
    found the release itself (a visit or a verb of finding beside the waste named: "Upon arrival I learned ..."),
    the operator speaks, or an official reported it; else it is a complaint ("complaint, not confirmed"; raw.
    record_kind_basis quotes the opening words), and it names no water ([205625], [188006], [200059]). DNR's
    complaints are a separate search, /focomp/Search/Complaints, not read here. material_as_written the line's material;
    quantity_as_written its quantity and unit as the page gives them ("1500.00 gal"); cause_as_written the incident
    statement; facility_as_written the name of the site the spill is tied to; fish_kill the page's Fish Kill box
    (DNR's fish kill database is the fuller record of kills). animal and animal_basis by fixed words, never a model
    (animal_of): ANIMAL_WORDS in the material ("Poultry litter" -> poultry, "Horse manure" -> horses), then ANIMAL_PHRASE in the incident
    statement and then the staff notes (an animal word that qualifies the waste or the operation: "liquid swine
    manure", "hog confinement", "layer manure", "feedlot runoff"; "Hog and cattle manure" names both; an operation
    the clause places as a neighbour, a landmark or a distance, or says was not involved, names none), then
    ANIMAL_WORDS in the responsible party's name, then in the site's name ("Wemark Dairy" -> cattle, "Iowa Select -
    Union Sow" -> swine); words of two animals in the deciding source -> mixed; none -> "not stated".
  - The site the spill is tied to (raw.site): its name, address, city, county and state (the form's State select) as
    the page gives them, and out_of_state true when the page marks the site "Out of State" (a Minnesota hauler's
    site, [219712]: state MN, with the city and county the form holds from Iowa's lists).
  - Responsible party (company or person), the reporter (name, company, title, telephone, e-mail), the staff who
    received and handled it, the staff notes with their dates and senders: in raw, as the page gives them.

Water reached (farm.water_reached), by fixed rules on the page's own words, never by a model
  The answer is yes, no or not stated. The pipeline obeys it: no lists the record with no colour even when it names a
  water, so a wrong no hides a release that reached water; not stated is the answer whenever the words do not settle
  it. Read on the material lines' medium, the incident statement and the dated staff notes. Each rule below has an
  example and its counter-example (the number in brackets is a staffActionId).
  0. The medium: a manure or poultry litter line whose medium is "Surface Water" is an entry to a water ([212039]:
     "Manure tank rollover at Vail and 320th, some manure entered intake", medium Surface Water: yes;
     water_reached_words "Medium: Surface Water"). A Surface Water line of another material (a fuel line) is not.
  1. Clauses (parts). The text is cut into sentences (a full stop or semicolon before a space or the end, a line
     break; never the full stop of an abbreviation: "Mr.", "St.", "Hwy.", "Co.", "approx.", "No. 4", "J. Smith"),
     each sentence at its contrast words (but, however, although, though, whereas, yet, instead) and at each "and" that
     opens a clause of its own (a verb follows it before any relative word). A denial covers only the water
     or thing named in its own clause; an entry to a water in any clause is yes for that water unless rule 3 or 4
     removes it. "Manure did not enter Mud Creek and instead reached Bear Creek": yes, Bear Creek. "No fish kill was
     observed and manure reached Bear Creek": yes. Counter-example: "Mud Creek and Bear Creek" and "into a ditch, and an
     unnamed tributary to the Rock River" ([195859]) stay one clause; "No manure entered the ditch and reached the
     creek" stays one clause, its "no" holding for both: no.
     An entry is a release verb then "into" or "to" and a water ("release to Four Mile Creek" [216613], "eventually
     into Buffalo Creek" [218499]); reached, entered, impacted, affected or held in a water, in any tense ("Manure
     reached a water of the state" [209322], "Manure reaches Bear Creek through the tile line", "The manure is contained
     in the farm pond" [180912]); a water said to be impacted ("Bear Creek was impacted"); or the waste found or seen in
     a water ("Manure was found in Bear Creek"). Counter-examples: a negation before the water ("before it reached the
     pond"); a distance ("stopped approximately 500' from the Turkey River" [209953], "about 100 yards south of Tipton
     Creek" [219510]); a finding after the water that it was not seen there ("Impact to Richland Creek not observed"
     [219194]); a verb whose subject is a water or a conduit ("The tributary flows into a private farm pond" [218723]);
     "Dead fish were found in Bear Creek" (no waste named). A release noun counts as the verb does: the discharge, an
     overflow, spillage ("spillage of waste to wetland"), and runoff in a phrase with no verb after the water and a
     waste or a production area named with it ("Production area runoff to Cedar Creek"; never "Clean runoff to Bear
     Creek is diverted around the lot", "Runoff to Bear Creek.", "Stormwater runoff to Bear Creek from the roof.", or
     what a place has as a rule, "The lot has runoff to Bear Creek during storms."). A named water the coordination
     passes over is reached too ("runoff to Duck Creek and Coldwater River": both). An either-or of a water and a place
     that is no water, in either order, does not say a water was reached and is hedged ("the discharge of manure
     wastewater to surface waters or property not under your control", an order's words under Water Code 13304, and
     "onto the field or into Bear Creek": not stated; "into Bear Creek or Mud Creek", "into the river or the creek" and
     "to Bear Creek or its tributaries" name waters: yes). A water is a creek, river, stream, brook, slough, tributary,
     lake, pond, reservoir, wetland, marsh, bayou, canal, "surface water", "water(s) of the state" ("WOS"), "receiving
     waters", "waters of the United States", a county or intercounty drain, a water body, a waterway that is not a
     grassed waterway, or a named Branch, Run, Fork, Bayou, Canal or Drain, its name before or after its kind ("Bayou
     Teche", "Lake Example") ("Red Run Drain": a county drain is a watercourse and so a water of the state in Michigan,
     Part 31 of NREPA; never a storm, tile, field or floor drain, a drain a generic word names, "the Ag Drain", or a
     named drain's tile, line or pipe); a ditch, a tile line or intake, a drain, a culvert, a ravine, a dry creek bed
     and a grassed waterway are not ("Manure entered intake" [219712]: not stated). A permit's, a design's or a rule's
     discharge is no release; one "without a permit", "in violation of" a prohibition or "not authorized" is. A name
     that goes on to a kind written in another case is the whole name ("South Fork Bad RIver"); a name spelt one letter
     apart from one already given is left out.
  2. No needs a clause that plainly says no water, no surface water or the named water was reached or affected, or
     that the waste was stopped short of or prevented from entering it ("No waterbodies or tile intakes impacted"
     [210370], "did not reach any surface water or drains" [211772], "The spilled manure was contained before in
     reached any surface water" [217634], "Manure was stopped short of Bear Creek", "Staff prevented manure from
     entering Bear Creek", "Bear Creek was not impacted"), and no clause anywhere that says or hedges an entry to any
     water. The denial forms "no impact(s) to|on <water>" and "no <water> impact(s)", where <water> is a water as rule
     1 defines it, are plain denials ("NO IMPACTS TO WATERWAYS AS EVERYTHING WAS CONTAINED ON THE ROAD", "NO IMPACT TO
     SURFACE WATER", "no impacts to waters of the state", "no waterway impacts", "no surface water impacts").
     Counter-examples, not stated: what was or was not observed ("No surface waters were observed to be
     impacted", "no visible manure was seen in the creek" [207699], "I didn't note any evidence that the spill had
     entered the the creek" [206583]); what was meant to be done ("to prevent manure from entering a dry creek"
     [206110]); where water is ("No water or tile intakes nearby" [209490]); that the spill was contained or cleaned
     up, with nothing about water ([219274]); a denial of other things ("There was no impact to wells", "no impacts to
     the road", "no impact to groundwater"); the impact form in a clause that holds a qualifier of knowledge,
     expectation or time anywhere ("no known impacts to waterways", "no impacts to waterways expected", "...
     anticipated", "... observed", "... apparent", "... at this time", "At this time no impacts to waterways",
     "Currently no impacts to surface water", "NO KNOWN BEAR CREEK IMPACTS", "no apparent waterway impacts":
     IMPACT_QUALIFIER), in a question ("No impacts to waterways?"), or negated ("It is not true that there were no
     impacts to waterways"). A farm-waste entry to a water in any clause or sentence wins over the impact form: "No
     impacts to waterways. Manure entered Bear Creek." is yes, Bear Creek (the other plain denials of water in general
     beside an entry leave it not stated, rule 8). A question ends at its mark: what follows it is read on its own.
     A text in capitals is read through its reading copy ("Texts in capitals", above water_reached).
  3. A hedge in a clause makes that clause not stated: may, might, could, possibly, potentially, likely, probably,
     appears, apparently, seems, believed, thought, suspected, unclear, unknown, unconfirmed, unsure, whether, a
     conditional "if" (never "if not more than", "even if", "as if"), "unable to observe", "cannot be ruled out", "could
     not determine" ("but
     complainant is unsure if pollution reaches the river", "COMPLAINANT WAS UNABLE TO OBSERVE IF WASTE HAS ENTERED
     POND"). "It appears manure reached Bear Creek", "Manure may not have reached Bear
     Creek", "No waters of the state or tiles appeared to be impacted" [211408]: not stated. A hedged entry to one water
     beside a denial of another is not stated: "Manure did not reach Mud Creek. It may have reached Bear Creek." keeps
     Bear Creek in waterbody_text. Counter-example: "An unknown amount entered Coon Creek directly" [168125] and "The
     amount of wastewater that entered the creek is unknown" are yes (the amount is unknown, not the entry); "On May 5"
     is a date.
  4. Another material: an entry whose own clause names another material as what entered (the last material named
     before the water: diesel, fuel, oil, milk, hydraulic fluid, silage ...) is not a farm-waste entry, wherever manure
     is mentioned: "The diesel spill entered Bear Creek. Manure was contained on land." and "Manure was contained on
     land and diesel entered Bear Creek": not stated. Counter-example: "Diesel and manure entered Bear Creek" and "The
     spill entered Bear Creek" (no material named, the spill holds manure): yes. Sediment, silt, soil or mud with no
     farm waste named before it is another material ("CAUSES LARGE AMOUNTS OF SEDIMENT FROM THE FIELD TO ENTER AN
     UNNAMED TRIBUTARY", "Sediment from the construction pad"); after the waste it is the waste's load ("Manure and
     mud washed into Bear Creek": yes), and so is mud or silt from a barnyard, a feedlot, a lot or a pen ("Mud from the
     barnyard ran into Bear Creek": yes). Plain water as what moved, with no waste named in its part, is no waste
     ("Water was still flowing to the stream", "A small amount of water was discharging ... into Example Creek": not
     stated); water that a word of colour, smell or contamination qualifies, that its part ties to the waste, a lot, an
     animal, the operation or its waste system (a holding or retention pond, a pit, a playa, a parlor), or "the water"
     alone, which is the water already named, stays the waste's ("Noted dark water running in the roadway ditch ...",
     "Water from the hog barn flowed into Bear Creek", "Water was overflowing from the holding pond into Bear Creek").
  5. A conduit: manure that entered a ditch, tile line, intake, drain or storm sewer, culvert, grassed waterway, ravine,
     gully or swale (or one it went on into: "went into a roadside ditch and into a culvert that impacts the Willamette
     River") that the record says leads, drains, flows, went to, impacts or is connected to a named water is an entry
     to that water, in
     the same sentence or another, its words quoted: "released manure to the road ditch that went to a un-named
     tributary of Roff Creek" [206517], "a release ... in to the storm drains ... The storm drains into Linn Creek"
     [183825], "Manure entered the road ditch which drains into Bear Creek": yes. Counter-examples: "Manure entered the
     road ditch" with no stated connection, "into a ditch which leads to a small private farm pond" (no named water),
     and "The ditch drains into Bear Creek" with no waste said to enter it: not stated.
  6. A tributary is a water of its own: "Manure entered a tributary of Bear Creek. Manure did not reach Bear Creek." is
     yes, tributary of Bear Creek. Counter-example: "Manure entered Bear Creek. Manure did not reach Bear Creek." is not
     stated.
  7. Tense and spelling: present and past ("reaches", "enters", "reached", "entered"), and the field notes' spellings
     of the water words (creek, creeek, crick, tributary, tribuary, trib, stream, river, lake, pond, slough, waterway,
     wetland) are kept as the source wrote them in the quoted words: "Manure reached Bear Creeek" is yes, "Bear
     Creeek"; "Manure did not reach Bear Creeek" is no.
  8. Two waters said to be reached, one of them denied elsewhere: yes for the one not denied ("Manure entered Mud Creek
     and Bear Creek. Manure did not reach Mud Creek.": yes, Bear Creek); a denial that may be of the water entered
     ("Manure entered the creek. Manure did not reach Bear Creek.") or of every water ("Manure entered the creek. No
     waters of the state were impacted."; the medium Surface Water with "No waterways were impacted.") leaves it not
     stated, never no. "No other waters impacted" denies none of the waters entered.
  9. waterbody_text holds only the named waters the words say were reached (yes) or may have been reached (not
     stated: "may have reached Richland Creek" [219194], err on the side of safety); a water the record says was not
     reached is never put there.
  10. Investigation prose (the complaint and inspection readers import these rules): a water with an owner before it
     is a water ("flowing into the complainant's pond", "Followed the flow to his private pond" [185382]: yes, no name);
     a pond of the waste system is no water ("Pond 1 ... into Pond 2", a holding, storage, settling, retention, lagoon
     or sediment pond), and one that overflows or discharges releases the waste ("The retention pond overflowed and
     entered Bear Creek", "The holding pond overflowed into Bear Creek": yes), nor is a facility's own pond a water by
     these words, and a fresh water pond is a water; the noun
     "discharge" is a release ("manure discharge into Example Creek" [189009]), a discharge fixture and a permit's or a
     design's discharge are not; a person or an animal going somewhere is no entry ("I went to the stream", "cattle are
     entering the creek"); an entry whose verb has would, will, should, typically, usually or generally as its own
     auxiliary is hedged ("it would flow into Lake Example"; never "We will issue an NOV because manure entered ..."),
     and a denial would, should or could govern is none ("would not make it"); storm water or rain water named as what moved, with no waste named, is not
     the waste, and a hose bib or a water line carries clean water; a clause that opens on a water or a conduit and its
     course ("The tributary passes through a large wetland area prior to reaching the river") is where that place
     goes, and so is a predicate whose subject, a water, a branch or a conduit, is in the part before it ("a branch that
     originates on Mr. Example's property and enters Kickapoo Creek"; a conduit's course to a named water is rule 5's
     link) or that follows "where" with the place's words on its way ("where a ditch crossing the property enters
     Example Creek"); a person who followed the flow found where it went only where the waste is named before ("Followed
     the flow to his private pond" after "manure leaving north pits"); "before" and "prior to" deny an entry only after
     an act that stopped the waste ("placed a plug ... prior to manure reaching the creek", which outranks a coded
     medium; "evaporated before reaching the creek", where the stop verb governs the waste of its clause, never a part
     of it: "where some of it infiltrated, before entering Bear Creek" is yes); "No." before a number, "No 2" and "#"
     are a number sign, never a negation ("Manure from Lagoon No. 3 overflowed into Bear Creek": yes); a measured
     result denies ("tests did not show
     contamination ... to the creek"); "no evidence ... and entered" keeps its "no"; "the lake" after the lake's name in
     the same clause is that lake; a text typed with every word capitalised is read through a reading copy as a text in
     capitals is (title_text). The readers' own selection rules keep the public WATER, WATER_NOUN, RELEASE, NEGATION
     (a number sign aside) and MATERIAL_WORD as they were; these rules read through REACHED_WATER, REACH_RELEASE,
     NEGATION_W and MOVER_WORD.
  Whose words (relays, relayed_parts, water_reached_own, staff_finding, party_report, official_report, third_party,
     non_staff_finding, who_speaks, log_account, account_only; the comments above them): a reader of a complaint
     system or an incident log reads water reached on the agency's own words only and decides record_kind by who
     speaks; this reader uses log_account for the field office's log.
  Whenever the rules disagree and none of them settles it: not stated. water_reached_words quotes the sentences of a
  yes (with "Medium: Surface Water" first when the medium decided); raw._no_water_reason quotes those of a no; a not
  stated answer keeps the sentences that bear on it in raw._water_words.
  Drain entered (farm.drain_entered_words): the clauses that say the waste entered, or was found in, a tile intake or
  inlet, a tile line, a drain tile, an intake, a storm drain or a storm sewer (DRAIN), quoted as the source wrote them,
  by the clause cutting of rule 1 and the checks of the water rules. The status build traces a record whose water_reached
  is "not stated" from its own point on these words; with yes the record is traced on its answer already, and with no
  the record is final, so the field is never written beside a no. Examples: "Manure entered intake" [219712],
  "Manure tank rollover at Vail and 320th, some manure entered intake" [212039] (medium Surface Water: yes, with
  these words), "The manure headed east down hill and ended up in the waterway and tile intake" [218609], "Manure was
  found in the tile" (the waste found in a drain is in it, as rule 1 reads a water). A predicate joined by "and" or
  "and then" keeps its clause's subject with its auxiliaries, negation and modal: "Manure spilled and then entered the
  intake" is an entry; in "No manure entered the ditch and then entered the tile" and "Manure has not spilled and
  entered the intake" the negation holds for both predicates, in "Manure may have overflowed and entered the intake"
  the hedge does; in "Diesel entered the ditch and then entered the intake" diesel is what entered. Never set from a
  clause:
  - that denies the entry: a negation before the drain in its own clause, or a finding after the drain ("Manure entered
    the intake: not confirmed", "Manure reached the intake? No."), or a later part or the next sentence that withdraws
    it ("Manure entered the intake but this was not confirmed", "although that could not be verified"; never "but did
    not reach the creek", a finding about another place);
  - that hedges ("It was reported an estimated 10 gallons may have entered the intake" [209322]), states a purpose ("to
    keep it out of the intake") or a distance ("flowed to within 50 feet of an intake", "A tile intake is located about
    150 yards away" [219270]), or names a drain with no entry ("berm around the downgradient tile intake" [213088],
    "There is a tile intake in the ditch" [218780]);
  - whose mover is not the waste: another material (rule 4: "Diesel entered the intake") or water with no waste named
    ("Storm water entered the intake", "Rain water ran into the tile", "Runoff from the road entered the intake"); a
    waste named with the water keeps the entry the waste's ("Manure mixed with rain water ran into the tile");
  - that names a road or field ditch, a ravine, a culvert, a dry creek bed, a grassed waterway, or a tile's outlet,
    where a tile empties, the whole outlet phrase set aside before any drain is matched ("field tile outlet", "tile
    drain outlet", "tile's outlet", "tile line outlet", "the outlet of the drain tile").
  A denial of something else leaves an entry in another clause standing ("No fish were seen near the intake. Manure
  entered the tile intake." is an entry). A clause that plainly denies waste reaching or entering a drain (DRAIN_NONE:
  "No waterbodies or tile intakes impacted" [210370], "did not reach any surface water or drains" [211772], "The
  sheriff stated no manure made it to the intake" [219270], "the intake was not reached", "No manure was found in the
  tile", "Manure was not found in the tile") wins over an entry anywhere on the page; a denial about something else
  ("No fish were found in the tile") denies nothing: a page that holds both gets no words, and its record is traced only
  by the distance rule (a point within 400 m of a mapped stream), as a record that names no water is.
  farm.water_reached is the whole answer: common.event sets raw.reached_water from it (yes True, no False, not stated
  absent; this reader never sets the flag), and the status build reads the block, never the page's words. The farm
  block and the medium rule take every active manure or poultry litter line: material_as_written and
  quantity_as_written list them all ("Manure; Poultry litter", "5000.00 gal; 3.00 ton"); volume_gal is their sum when
  every one is in gallons, volume_text their sum in one unit, else each line's quantity listed.

Identity and the other Iowa reader
  The bypass reader (ingest/ia_dnr_focomp.py, source ia-dnr-focomp-incoming-reports) reads facility pages and their
  Incoming Report pages only (keyed on incomingReportID) and follows no spill link; this reader reads spill pages
  only (keyed on staffActionId). Their event ids carry their own source ids and never meet.

Run from pipeline/: python -m ingest.ia_dnr_focomp_spills [--budget N] [--since MM/DD/YYYY] [--at ISO]
    [--listing-file MATERIAL_ID=answer.html ...] [--spill-file STAFF_ACTION_ID=page.html ...]
    [--state PATH] [--out PATH] [--raw-dir DIR]
  --since asks for the spills received on or after that day only (a short listing: none is marked unlisted);
  --listing-file and --spill-file read saved answers and pages instead of the network (tests, replays).
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp as F
from ingest.echo_pacing import Requests

SOURCE_ID = "ia-dnr-focomp-spills"
BASE = F.BASE
SEARCH_PAGE = BASE + "/Search/Spills"
SEARCH_POST = BASE + "/Search/SpillSearch"
DETAIL_URL = BASE + "/Detail/Spill?staffActionId={sid}"
MANURE, POULTRY_LITTER = "3869", "4148"
MATERIALS = {MANURE: "Manure", POULTRY_LITTER: "Poultry litter"}
STATE_PATH = BUILD_DIR / "ia-dnr-focomp-spills-state.json"
TZ_NAME = F.TZ_NAME
AUTHORITY = "Iowa Department of Natural Resources, field office spill records"
PAGE_BUDGET = 30            # spill pages a normal run, never more, whatever the queue holds
HISTORY_BUDGET = 90         # spill pages a run while the backlog remains (page_budget), never more
MAX_REDIRECTS = 5           # redirect hops a listing POST may follow, each one counted as a request
FULL_LIST_H = 20
RECENT_DAYS = 120
NEW_DAYS = 30
REREAD_H = F.REREAD_H
BACKFILL_FROM = "2000-01-01"
# the queues' shares and the retry bound: the bypass reader's own (ingest/ia_dnr_focomp.py)
RETRY_SHARE = F.RETRY_SHARE
BACKLOG_SHARE = F.BACKLOG_SHARE
MAX_READ_FAILURES = F.MAX_READ_FAILURES
retry_wait_h = F.retry_wait_h
SLOW_RETRY_H = 7 * 24       # a spill never read that failed MAX_READ_FAILURES times is tried again once a week
WALL_S = 420                # page reads stop after this many seconds of the run (the feed's cap is 600)
PAUSE_S = 1.0               # between two requests to the host
# the version of the fields saved for each spill (state spills[sid].fields_version): 2 adds the site's state and its
# "Out of State" mark (raw.site.state, raw.site.out_of_state); a spill saved under an older version is read again once,
# in the history's share of the budget (spills_to_read), its saved fields kept until a read succeeds
FIELDS_VERSION = 2
LIST_HEADER = ["View", "Spill Number", "Spill Location", "County", "Responsible Party", "Staff", "Received Date",
               "Status", "Completed Date", "Material", "Quantity"]
# the spill form's controls a page must carry for its fields to replace an earlier read: a page that drops or renames
# one is a failed read, never a record of nulls
REQUIRED_INPUTS = ("SpillID", "SpillNumber", "StaffActionID", "ReceivedDate", "ReceivedTime", "DiscoveredDate",
                   "DiscoveredTime", "SpillLocation.Latitude", "SpillLocation.Longitude", "Materials[0].MaterialName",
                   "Materials[0].materialID", "Materials[0].Quantity")
REQUIRED_SELECTS = ("IsClosed", "Materials[0].MediumTypeID", "Materials[0].UnitTypeID")
REQUIRED_TEXTAREAS = ("IncidentStatement",)
UNIT_WORDS = {"gal": ("gallon", "gallons"), "lbs": ("pound", "pounds"), "ton": ("ton", "tons"),
              "qt": ("quart", "quarts")}

# ---------------------------------------------------------------- the animal, by fixed words
_ANIMAL_ALT = {
    "cattle": r"dairy|dairies|beef|cattle|cows?|calf|calves|heifers?|steers?|feedlots?",
    "swine": r"hogs?|swine|sows?|pigs?|pork|farrow\w*|finisher",
    "poultry": r"poultry|chickens?|turkeys?|broilers?|pullets?|egg|eggs|hens?",
    "horses": r"horses?|equine",
}
ANIMAL_WORDS = {a: re.compile(rf"\b(?:{alt})\b", re.I) for a, alt in _ANIMAL_ALT.items()}
# the animal in the incident statement or a staff note: an animal word that qualifies the waste or the operation in
# the same clause ("liquid swine manure", "confinement cattle manure", "liquid confinement dairy manure", "swine
# manure (nursery)", "hog confinement"): the animal word, then at most three qualifying words (ANIMAL_QUALIFIER), then
# a waste word; or the animal word directly before an operation word. Never an animal word that names a place ("Turkey
# River", "Hog Hollow Road", "Dairy Lane"), a person, or animals seen ("cattle were seen in the creek"); an operation
# word in the possessive names a neighbour of the release, not its source ("the hog barn's neighbour called")
ANIMAL_QUALIFIER = (r"(?:liquid|solid|dry|semi-?solid|wet|raw|fresh|stockpiled|stacked|bedded|bedding|confinement|"
                    r"confined|nursery|finishing|finisher|farrowing|gestation|wean\w*|feeder|feedlot|open\s+lot|lot|"
                    r"deep\s+pit|pit|lagoon|basin|barn|yard|layer|turkey|dairy|beef|swine|hog)")
# the waste words of this rule: runoff counts here ("feedlot runoff", "dairy runoff", "hog lot runoff")
ANIMAL_WASTE = r"(?:manure|litter|slurry|effluent|waste(?:water)?|run-?off)"
ANIMAL_OPERATION = (r"(?:confinements?|barns?|buildings?|facilit(?:y|ies)|feedlots?|operations?|sites?|units?|"
                    r"farms?|lots?)(?!['’]s?\b)(?!\s+(?:Road|Rd|Lane|Ln|Avenue|Ave|Street|St|Drive|Dr|Trail|Blvd)\b)")
# "layer" is poultry only directly before a waste word ("layer manure", "layer litter"; "a layer of manure" is none)
_PHRASE_ALT = dict(_ANIMAL_ALT, poultry=_ANIMAL_ALT["poultry"] + rf"|layers?(?=\s+{ANIMAL_WASTE}\b)")
_PHRASE_TAIL = rf"(?:(?:\s+{ANIMAL_QUALIFIER}\b){{0,3}}\s+(?P<waste>{ANIMAL_WASTE})\b|\s+(?P<op>{ANIMAL_OPERATION})\b)"
ANIMAL_PHRASE = {a: re.compile(rf"\b(?:{alt})\b{_PHRASE_TAIL}", re.I) for a, alt in _PHRASE_ALT.items()}
PHRASE_WORDS = {a: re.compile(rf"\b(?:{alt})\b", re.I) for a, alt in _PHRASE_ALT.items()}
# animal words joined by "and", "or", "&", "/" or a comma before one waste or operation word: "Hog and cattle manure",
# "swine and dairy manure", "hog/cattle manure" (each animal named, the whole phrase quoted)
_ANY_ANIMAL = "|".join(_PHRASE_ALT.values())
ANIMAL_COORD = re.compile(rf"\b(?:{_ANY_ANIMAL})\b(?:\s*(?:/|&|,)\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+)"
                          rf"(?:(?:{_ANY_ANIMAL})\b(?:\s*(?:/|&|,)\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+))*"
                          rf"\b(?:{_ANY_ANIMAL})\b{_PHRASE_TAIL}", re.I)
# an operation the clause places as a neighbour, a landmark or a distance from the release is not its source:
# "near the neighbour's dairy farm", "the neighboring hog confinement", "across the road from a turkey barn", "next to
# the Smith hog site", "500 feet from a hog barn"
# a name in the gap is a capitalised word that is not a joining or place word ("the Smith hog site"; in "NEAR THE DAIRY
# BARN AND HOG BARN" the capital AND is no name)
_PLACE_GAP = (r"(?:(?:the|a|an|this|that|its|their)\s+)?(?:(?:[\w.-]+(?:'s|’s|s'|s’)|"
              r"(?-i:(?!(?:AND|OR|NOR|THE|AN?|AT|ON|IN|OF|BY|TO|FROM|NEAR|WITH)\b)[A-Z][\w.-]*)|"
              r"neighbo(?:u)?ring|adjacent|nearby|other)\s+){0,3}")
ANIMAL_PLACED = re.compile(rf"(?:\b(?:neighbo(?:u)?r(?:s|'s|’s|s'|s’|ing)?|adjacent(?:\s+to)?|nearby|next\s+to|near|"
                           rf"across\s+(?:the\s+(?:road|street|highway|field|ditch)\s+)?from|"
                           rf"(?:north|south|east|west)(?:east|west)?(?:ward)?\s+(?:of|from)|past\s+the|"
                           rf"(?:down|up)(?:hill|stream|slope)\s+(?:of|from))|"
                           rf"(?:\d[\d,.]*\s*|\b(?:a|an|one|two|three|half\s+a)\s+(?:(?:quarter|half)\s+)?)"
                           rf"(?:'|feet|foot|ft|yards?|yds?|miles?|mi)\.?\s+(?:away\s+)?(?:from|of|to))\s+"
                           rf"{_PLACE_GAP}$", re.I)
# an operation joined to one already placed, in the same part, with no verb after it: "near the dairy barn and hog
# barn" places both
ANIMAL_JOINED = re.compile(r"\s*(?:,\s*)?(?:(?:and|or|&)\s+)?(?:(?:the|a|an)\s+)?", re.I)
# the clause denies the operation's part ("was not involved") or the waste ("this was not hog manure")
ANIMAL_UNINVOLVED = re.compile(r"\b(?:(?:was|were|is|are|has|have)\s*(?:not|n't)|not|never)\s+(?:been\s+)?"
                               r"(?:involved|the\s+source|responsible|related|associated)\b|\buninvolved\b|"
                               r"\bunrelated\b", re.I)
ANIMAL_DENIED = re.compile(r"(?:\bnot|\bnever|n't)\s+(?:[\w-]+\s+){0,2}$", re.I)

# ---------------------------------------------------------------- water reached, by fixed words
# the kinds of water and their spellings in field notes, kept as the source wrote them in the quoted words
NAMED_KIND = r"(?:Creek|Creeek|Crick|River|Lake|Pond|Branch|Run|Slough|Reservoir|Brook|Fork|Marsh)"
# a named water: capitalised words and a capitalised kind ("Four Mile Creek", "Turkey River", "UT Buck Creek"), with a
# tributary before it in any case ("Unnamed Tributary to Roberts Creek", "a un-named tributary of Roff Creek", "a UT to
# Jones Creek"); the name part is matched case-sensitively, so "going to run" or "the creek" names no water
_NAME = rf"(?-i:(?:[A-Z][\w'’.-]*\s+){{1,4}}{NAMED_KIND})\b"
_TRIB = r"(?:(?:un-?named\s+)?(?:tributary|tribuary|trib\.?|(?-i:UT))\s+(?:of|to)\s+(?:the\s+)?)"
NAMED_WATER = rf"(?:{_TRIB}?{_NAME})"
NAMED_CASE = re.compile(NAMED_WATER, re.I)
# a water with no name; "run" and "branch" count only in a name, a grassed waterway is a field's, not a water
# a pond of the waste system is no water: a waste, wastewater, manure, effluent, lagoon, holding, storage, settling,
# treatment, evaporation or sediment pond, or a pond numbered as a lagoon cell is ("Pond 1 was not flowing over the
# spillway into Pond 2", "a sediment pond that is draining to an unnamed tributary"); a fresh water pond is a water
# ("RCS #2 overflowing and entering a fresh water pond"); a retention pond holds a feedlot's runoff (Texas's retention
# control structure) and is the waste system's
_POND_SYSTEM_WORDS = ("waste", "wastewater", "manure", "effluent", "lagoon", "holding", "storage", "settling",
                      "treatment", "evaporation", "sediment", "retention")
_POND = (r"(?:(?:fresh\s*-?\s*water|freshwater)\s+)?" + "".join(rf"(?<!{w}\s)" for w in _POND_SYSTEM_WORDS) +
         r"ponds?(?!\s*(?:#|no\.?)?\s*\d)")
# a pond of the waste system by the same words (_POND's lookbehinds) or by its number
SYSTEM_POND = (rf"(?:\b(?:{'|'.join(_POND_SYSTEM_WORDS)})\s+ponds?\b|"
               r"\bponds?\s*(?:#|no\.?)?\s*\d+\b)")
WATER_NOUN = (r"(?:(?:un-?named\s+)?(?:creeks?|creeeks?|cricks?|rivers?|streams?|brooks?|sloughs?|tributar(?:y|ies)|"
              r"tribuar(?:y|ies)|tribs?\.?|lakes?|ponds?|reservoirs?|wetlands?|marsh|surface\s+waters?|"
              r"waters?\s+of\s+the\s+state|(?-i:WOS)|(?<!grassed\s)(?<!grass\s)waterways?|water\s*ways|"
              r"water\s*bod(?:y|ies)|waterbod(?:y|ies)))\b")
WATER = rf"(?:{NAMED_WATER}|{WATER_NOUN})"
# the water rules' own: WATER_NOUN and WATER without a pond of the waste system (_POND). WATER_NOUN and WATER keep every
# pond for the readers that select records by them ("the manure ponds ... may have been overtopped")
# a marsh may carry a word of its kind before it ("INTO A HAY MARSH")
# the water rules' own waters beside WATER_NOUN, each a water by the law that defines the receiving water: a bayou (a
# slow stream); a canal (an open channel that carries surface water on: California's Water Code 13050(e) counts "any
# surface water" a water of the state, and the regional boards cite discharges "into MID canal"); "receiving waters", the
# permit's word for the water a discharge goes to; "waters of the United States", the Clean Water Act's (33 U.S.C.
# 1362); a county or intercounty drain (Michigan's county drains are watercourses and so waters of the state under
# Part 31 of NREPA: "Discharge to county drain due to failed pipe system"), never its tile, line or pipe
_DRAIN_PART = r"(?!\s+(?i:tiles?|lines?|pipes?|piping|outlets?|inlets?|grates?|covers?|boxes?|systems?)\b)"
_MORE_WATER = (r"(?:bayous?|(?:(?:(?-i:[A-Z][\w.-]*)|open|irrigation|freshwater|fresh\s+water|main|lateral|supply|"
               r"district|concrete|lined)\s+){0,5}canals?|receiving\s+(?:waters?|streams?)|waters?\s+of\s+the\s+"
               r"(?:united\s+states|u\.?\s?s\.?)(?:\s+of\s+america)?|(?-i:WOTUS)|"
               rf"(?:inter-?\s*)?county\s+drains?\b{_DRAIN_PART})\b")
REACHED_WATER_NOUN = (WATER_NOUN.replace("ponds?", _POND, 1).replace("|marsh|", r"|(?:[a-z]+\s+)?marsh(?:es)?|", 1)
                      .replace("(?:(?:un-?named", f"(?:{_MORE_WATER}|(?:un-?named", 1))
# a name of the water rules' own kinds beside NAMED_KIND: a Bayou, a Canal, and a named Drain ("Red Run Drain", "South
# Medina Drain", "Dixie Drain 5"): a drain with a proper name is a mapped watercourse (Michigan's county drains are
# "watercourses" and so waters of the state under Part 31 of NREPA, MCL 324.3101; California's Imperial Valley drains
# are named "waters of the United States" in the board's own words), never a storm, tile, field, floor, French, roof,
# trench, area, yard, sanitary, sewer, catch-basin, footing or main drain, a drain a generic word names ("the Ag Drain",
# "the County Drain", a water with no name) or a named drain's tile, line or pipe ("the Smith Drain tile": a conduit)
_DRAIN_NAMED = "".join(rf"(?<!\b{w}\s)" for w in (
    "Storm", "Tile", "Field", "Floor", "French", "Roof", "Trench", "Area", "Yard", "Sanitary", "Sewer", "Catch",
    "Footing", "Basin", "Main", "Drainage", "Gutter", "Shower", "Sink", "Ag", "Agricultural", "Farm", "Barn", "Lot",
    "Feedlot", "Pit", "Parlor", "Lagoon", "Manure", "Silage", "Bunk", "Pad", "Private", "County", "Intercounty",
    "Road", "Ditch", "Driveway", "Perimeter", "Curtain", "Interceptor", "Surface", "Subsurface", "Underground",
    "Pipe", "Culvert", "Gravity", "Outlet", "Inlet", "Center", "Open", "The")) + "Drain" + _DRAIN_PART
# a name after its kind ("Bayou Teche", "Lake Example"), its words never a road's, a place's or a county's
_PLACE_WORD = (r"(?:County|Road|Rd|Street|St|Drive|Dr|Lane|Ln|Avenue|Ave|Highway|Hwy|Trail|Bridge|Township|Twp|City|"
               r"Park|Estates|Village|Subdivision|School|Elementary|Church|Golf|Apartments|Farms?|Dairy|Ranch|Feedlot|"
               r"Shores?|Heights|Hills|Campground|Boulevard|Blvd|Court|Ct|Place|Way|Circle|Area|District|Association|"
               r"Inc|LLC|Co|Company)")
_KIND_FIRST_NAME = (rf"(?-i:(?:Bayou|Lake)(?:\s+(?:(?:of|Of)\s+(?:the|The)\s+)?(?!{_PLACE_WORD}\b)[A-Z][\w'’-]*)"
                    r"{1,3})")
_REACHED_NAME = (rf"(?:(?-i:(?:[A-Z][\w'’.-]*\s+){{1,4}}(?:{NAMED_KIND}|Bayou|Canal|{_DRAIN_NAMED}))|"
                 rf"{_KIND_FIRST_NAME})\b")
REACHED_NAMED_WATER = rf"(?:{_TRIB}?{_REACHED_NAME})"
REACHED_NAMED_CASE = re.compile(REACHED_NAMED_WATER, re.I)
REACHED_WATER = rf"(?:{REACHED_NAMED_WATER}|{REACHED_WATER_NOUN})"
# a place that carries water on to a water: a ditch, a tile line or intake, a drain or storm sewer, a culvert, a grassed
# waterway, a ravine, a gully, a swale (rule 5)
CONDUIT = (r"(?:(?:road\s*|roadside\s+|road-side\s+|field\s+|drainage\s+|storm\s+)?ditch(?:es)?|"
           r"(?:tile\s+)?(?:intakes?|inlets?)|tile(?:\s+lines?|\s+outlets?|s)?|(?:storm\s+)?drains?\b(?!\s+(?:in)?to)|"
           r"storm(?:\s+sewers?)?\b|sewers?|culverts?|grass(?:ed)?\s+waterways?|ravines?|gull(?:y|ies)|swales?|"
           r"(?:(?:storm\w*|grass(?:ed)?|natural)\s+)?drainage\s*ways?)")
# the words before a water: articles, a few adjectives, and a landowner ("the complainant's pond", "his pond", "the
# neighbors' creek"; a capitalised word with 's is part of a name, "Smith's Creek", and is left to the name). A
# facility's, an operation's or a farm's own pond may be a pond of its waste system and is no water by these words
# ("Manure flowed into the facility's pond")
_OWNER = (r"(?-i:(?!(?:facility|facilities|operation|operations|operator|operators|farm|farms|dairy|dairies|site|barn|"
          r"confinement|feedlot|lagoon|company|cafo|plant|producer)(?:'s|’s|s'|s’))[a-z][\w-]*(?:'s|’s|s'|s’))")
_ART = (r"(?:(?:the|a|an|another|other|any|nearby|adjacent|small|private|farm|neighboring|neighbouring|his|her|their|"
        rf"its|my|our|{_OWNER})\s+)*")
# "into a ditch, and an unnamed tributary to the Rock River": a place and then the water, both reached
_COORD = r"(?:(?:[\w'-]+[\s,]+){1,3}?(?:and|then)\s+)?"
RELEASE = (r"(?:entered|enter(?:s|ing)?|reached|reach(?:es|ing)?|impacted|flow(?:ed|s|ing)?|ran|run(?:s|ning)?|went|"
           r"go(?:es|ing)?|drain(?:ed|s|ing)?|discharg(?:ed|es|ing)|released?|releasing|spill(?:ed|s|ing)?|wash(?:ed|es)|"
           r"seep(?:ed|s|ing)|emptied|pump(?:ed|ing)|leak(?:ed|ing)|travel(?:l?ed|l?ing)|roll(?:ed|ing)|"
           r"ended\s+up|got|made\s+(?:it|its\s+way)|eventually|overflow(?:ed|ing)|spread(?:s|ing)?|"
           r"back-?flow(?:ed|ing|s)?)")
# the words between the release and the water may not pass to another place that leads on ("into a ditch which
# leads to a small private farm pond", "a dry ravine that feeds a UT to Jones Creek"): that is rule 5's, not a reach;
# the full stop of a number sign is no sentence's end ("discharging from RCS No. 2 into Bear Creek")
_GAP = (r"(?:(?!\b(?:which|that|leads?|leading|feeds?|feeding|toward|towards|where)\b)"
        r"(?:[^.;\n]|(?<=\bno)\.(?=\s*[#\d]))){0,80}?")
# "release to Four Mile Creek", "eventually into Buffalo Creek", "entered into the Unnamed Tributary to Roberts Creek"
# the reach rule's release words: RELEASE and the noun "discharge" ("Coupler broke causing manure discharge into Clark
# Creek", "Discharge to water of the state occurred"), never a discharge fixture ("The discharge pipe to Bear Creek was
# capped", "The discharge structure to the unnamed tributary was closed") and never "to discharge", what may be done
_FIXTURE = (r"pipes?|points?|structures?|lines?|valves?|outlets?|permits?|hoses?|ports?|risers?|areas?|locations?|"
            r"ditch\w*|channels?|boxes?|culverts?|spillways?|piping|elevations?|limits?|monitoring|records?")
REACH_RELEASE = (rf"(?:(?:discharg(?:ed|es|ing)|(?<!\bto\s)discharge)(?!\s+(?:{_FIXTURE})\b)|"
                 r"(?:overflows?|spillage)(?=\s+(?:of|from|in(?:to)?|to)\b)|runoffs?(?=\s+(?:of|in(?:to)?|to)\b)|"
                 r"(?<=\bto\s)runoff\b|"
                 rf"washing|{RELEASE})")
# a part that speaks of a permit or a design is the permit's, never a release, for a discharge word ("The facility's
# discharge to Bear Creek is permitted under NPDES", "The lagoon has a designed discharge to Bear Creek in a 25-year
# storm", "The only permitted discharges to Bear Creek are boiler blow-down water"), or a rule's words ("The discharge of
# wastewater to surface waters from cropland is prohibited")
# ("allowing manure to backflow into ..." is what the operation let happen, never a permit's word)
PERMIT_PART = re.compile(r"\b(?:permit\w*|authori[sz]\w*|allow(?!ing\b)\w*|design\w*|npdes|prohibit\w*|shall)\b", re.I)
# a permit or a prohibition the discharge broke is no permit's discharge ("Discharge of pollutants to a water of the
# United States without a National Pollutant Discharge Elimination Permit", "... in violation of a Basin Plan
# prohibition"), nor is one the record says was not authorized ("Discharge was considered to a waters of the state and
# not authorized")
PERMIT_BROKEN = re.compile(r"\b(?:without|in\s+violation\s+of|violat\w*|contrary\s+to)\s+(?:(?:a|an|the|any|its|their)\s+)?"
                           r"(?:[\w-]+\s+){0,5}?(?:permit\w*|prohibitions?|authori[sz]ations?)\b|"
                           r"\b(?:was|were|and)\s+(?:(?:also|thus|therefore|so)\s+)?not\s+(?:authori[sz]ed|permitted)\b",
                           re.I)
# "run-off" as the noun before its own verb is no release verb ("MANURE RUN-OFF WILL DRAIN TO DITCH ..."); as a verb it
# is ("CAUSING MANURE TO RUN-OFF THE FIELD INTO A TRIBUTARY")
RUNOFF_NOUN = r"(?!run-?off\s+(?:will|would|was|were|is|are|has|had|drain\w*|flow\w*|enter\w*|ran|went|reach\w*|from|and|,)\b)"
# the nouns runoff ("runoff", or "run-off to"), overflow and spillage are an entry only in a phrase with no verb between
# the noun and the water nor after the water ("Production area runoff to Cedar Creek.", "resulted in runoff to
# waterbody", "Runoff of manure to ditch to ...", "Overflow of front runoff pond into Red Run Drain"; never "Clean runoff
# to Bear Creek is diverted around the lot", "the runoff into the creek was stopped", "The overflow event carried a large
# amount of the concentrated duckweed into the creek"); "to runoff" is the verb ("caused manure to runoff the feedlot into
# Upper Brush Creek")
RUNOFF_TO = re.compile(r"^(?:runoffs?|overflows?|spillage)\b(?!\s+(?!(?:of|in(?:to)?|to|from)\b)\w)|"
                       r"^run-offs?\s+to\b", re.I)
# the noun runoff is the waste's only with a waste or a production area named in its part ("Production area runoff to
# Cedar Creek", "Runoff of manure to ditch", "Land application runoff to Duck Creek", "resulted in runoff to waterbody"
# after "land application of manure"); never bare runoff, storm water's or a roof's ("Runoff to Bear Creek.",
# "Stormwater runoff to Bear Creek from the roof."); a lot's storm water is its runoff, as _mover reads it
RUNOFF_WASTE = re.compile(r"\b(?:manure|litter|slurry|effluent|lagoons?|feces|fecal|waste\w*|sludge|leachate|silage|"
                          r"process\s+water)\b", re.I)
RUNOFF_SOURCE = re.compile(rf"{RUNOFF_WASTE.pattern}|\b(?:production\s+areas?|feed\s*lots?|lots?(?!\s+of\b)|"
                           rf"barnyards?|(?:open\s+)?yards?|pens?|corrals?|land[-\s]+appli\w+|"
                           rf"appli(?:ed|cation)\s+(?:fields?|areas?|sites?)|{'|'.join(_ANIMAL_ALT.values())})\b", re.I)
# what a place has as a rule is no record of what it did ("The lot has runoff to Bear Creek during storms.")
RUNOFF_HABIT = re.compile(r"\b(?:has|have|had)\s+(?:(?:\w+\s+){0,2}?)run-?offs?\b|"
                          r"\bduring\s+(?:\w+\s+)?(?:storms|rains|rain\s+events|storm\s+events|rainfall\s+events|"
                          r"wet\s+weather)\b|\bwhen(?:ever)?\s+it\s+rains\b|\bafter\s+(?:\w+\s+)?rains\b", re.I)


def _runoff_of_waste(part: str, start: int) -> bool:
    """Whether the noun runoff at start is the waste's (RUNOFF_SOURCE in its part, the word itself left out); a roof's
    runoff needs a waste word (RUNOFF_WASTE)."""
    rest = part[:start] + " " + re.sub(r"^run-?offs?", " ", part[start:], flags=re.I)
    if not RUNOFF_SOURCE.search(rest):
        return False
    return not re.search(r"\broofs?\b", part, re.I) or bool(RUNOFF_WASTE.search(rest))


# (a release "downstream in" a water is in it: "stopped any further discharge downstream in Eskes Drain")
REACH_INTO = re.compile(rf"\b{RUNOFF_NOUN}{REACH_RELEASE}\b{_GAP}\b(?P<prep>into|in\s+to|to|(?:down|up)stream\s+in)\s+"
                        rf"{_COORD}{_ART}(?P<w>{REACHED_WATER})", re.I)
# a release's path that goes on "then into" a water, the release verb earlier in the clause ("THE MAJORITY OF THE MANURE
# FLOWED TO THE NORTH THROUGH THE FARMERS FIELD THEN ONTO THE NEIGHBORS PROPERTY/FIELD AND THEN INTO A HAY MARSH")
REACH_THEN = re.compile(rf"\b(?:and\s+)?then\s+(?:in)?to\s+{_ART}(?P<w>{REACHED_WATER})", re.I)
# "Manure reached a water of the state", "reaches Bear Creek", "enters Bear Creek", "impacted Bear Creek", "The manure
# is contained in the farm pond" (held in a water is in it)
REACH_VERB = re.compile(rf"\b(?:reached|reach(?:es|ing)?|entered|enter(?:s|ing)?|impacted|affected|"
                        rf"contained\s+(?:in|within)|impacts?\s+(?:in|to|on))\s+{_ART}(?P<w>{REACHED_WATER})", re.I)
# "Manure was found in Bear Creek", "manure was observed in the creek": what is seen in a water is in it, when the
# words before name the waste (dead fish found in a creek say nothing of what entered it)
REACH_SEEN = re.compile(rf"\b(?:observed|found|seen|present|visible|detected|noted|floating)\s+(?:in|within)\s+{_ART}"
                        rf"(?P<w>{REACHED_WATER})", re.I)
# "Bear Creek was impacted", "The pond was likley impacted", "the creek was heavily polluted"
REACH_PASSIVE = re.compile(rf"(?P<w>{REACHED_WATER})\s+(?:was|were|is|are|has\s+been|have\s+been|had\s+been)\s+(?:\w+\s+)?"
                           r"(?:impacted|affected|reached|entered|contaminated|polluted)\b", re.I)
# the same statement written as a field note with no verb before the participle ("river heavily impacted, dead fish
# observed from bridge", Virginia DEQ's follow-up on report 324717; "creek contaminated with manure"; "The creek
# contaminated downstream"): only the participles of harm (never "reached" or "entered", which with a water before them
# say where that water goes), with at most one adverb in -ly between, and the participle ending its phrase (a mark, the
# clause's end, or by, with, from, and, or a word of place or time after it), so "the river impacted the lake" is no
# entry
_HARM = r"(?:impacted|affected|contaminated|polluted)"
_AFTER_HARM = (r"(?=\s*(?:[,;:.)?]|$)|\s+(?:by|with|from|and|downstream|upstream|below|above|nearby|throughout|along|"
               r"near|at|in|on|for|since|after|during|today|yesterday|again|overnight)\b)")
REACH_PASSIVE_BARE = re.compile(rf"(?P<w>{REACHED_WATER})\s+(?:\w+ly\s+)?{_HARM}{_AFTER_HARM}", re.I)
# a water said harmed is an entry only when the water is the clause's subject: nothing but an article before it in its
# part ("Soil near the creek heavily impacted" says the soil was; "The company Millcreek affected" names no water), and
# never a word inside another word
HARM_SUBJECT = re.compile(r"^[\W\d]*(?:(?:the|a|an|this|that)\s+)?$", re.I)
# the plain denials of the same forms ("The pond was not polluted", "the creek was not impacted", "creek not
# contaminated"): read with the denials (denials_in), under the same subject rule
HARM_NONE = re.compile(rf"(?P<w>{REACHED_WATER})\s+(?:(?:was|were|is|are|has|have|had)\s+)?(?:not|never)\s+(?:been\s+)?"
                       rf"(?:\w+ly\s+)?{_HARM}\b", re.I)
# a hearsay, an attribution, a presumption or a condition on a water said harmed ("the creek was reportedly impacted",
# "river allegedly polluted", "The caller said the creek heavily impacted", "If the creek heavily impacted, call DEQ"):
# the entry is hedged (rule 3), never a yes; the denials keep their own reading of these words
# an either-or of a water and a place that is not a water, in either order: "to surface waters or property not under
# your control", "into the creek or onto the field", "onto the field or into the creek"; an either-or of two waters
# names a water reached ("into Bear Creek or Mud Creek", "into the river or the creek", "to Bear Creek or a tributary of
# Bear Creek", "to Bear Creek or its tributaries")
_EITHER_TO = r"(?:(?:to|into|in\s+to|onto|on\s+to|on|in|across|over)\s+)"
EITHER_OR = re.compile(rf"^\s*,?\s*(?:and/)?or\s+{_EITHER_TO}?(?!{_ART}{REACHED_WATER})\w", re.I)
EITHER_BEFORE = re.compile(rf"\b{_EITHER_TO}(?!{_ART}{REACHED_WATER})(?:[\w'’-]+\s+){{1,5}}?(?:and/)?or\s+"
                           rf"{_EITHER_TO}?{_ART}$", re.I)
# a conditional "if" (never "if not more than", "even if", "as if": "We observed manure entering Bear Creek, if not
# more"; "Manure flowed into Bear Creek if not stopped" is a condition)
IF = r"(?<!\beven\s)(?<!\bas\s)if(?!\s+not\s+(?:more|less)\b(?:\s+than\b|\s*[.,;:)]|\s*$))"
# "States" of "the United States" is no verb of speech
STATES = r"(?<!\bunited\s)states"
HEARSAY = re.compile(rf"\b(?:reportedly|allegedly|presumably|supposedly|purportedly|said|says|stated|{STATES}|told|"
                     rf"claim\w*|alleg\w*|according\s+to|believe\w*|{IF}|unless|in\s+case)\b", re.I)
# rule 5: the waste went into a conduit ("released manure to the road ditch", "Manure entered the tile line") ...
CONDUIT_ENTRY = re.compile(rf"\b(?:{RELEASE}\b{_GAP}\b(?:into|in\s+to|to|in|down)|reached|entered|enters?)\s+{_ART}"
                           rf"(?P<c>{CONDUIT})", re.I)
NAME_OF_PLACE = re.compile(r"\s+(?:bridge|road|rd|lane|ln|street|drive|highway|hwy|crossing|park|church|school|estates|"
                           r"subdivision|trail|avenue|ave|elementary|golf|apartments|village|ranch|dairy|farms?|"
                           r"feedlot|feeders|cattle|road\s+bridge)\b\.?", re.I)
NAME_GOES_ON = re.compile(rf"(?:\s+(?-i:[A-Z][\w'’.-]*)){{0,3}}\s+(?=(?-i:[A-Z]))(?i:{NAMED_KIND}|Bayou|Canal|Drain)\b")
LEAD_NAMED = re.compile(rf"(?<![\w'’-]){_ART}(?P<w>{REACHED_NAMED_WATER})", re.I)
CONDUIT_ON = re.compile(rf"\s*,?\s*(?:and\s+)?(?:then\s+)?(?:in)?to\s+{_ART}(?P<c>{CONDUIT})", re.I)
# ... and the record says the conduit leads, drains, flows or went to a named water ("the road ditch that went to a
# un-named tributary of Roff Creek", "The ditch drains into Bear Creek")
CONDUIT_LINK = re.compile(rf"(?P<c>{CONDUIT})\s*,?\s*(?:(?:which|that|where)\s+)?(?:then\s+|eventually\s+|also\s+)?"
                          r"(?:continues?\s+to\s+|continued\s+to\s+)?"
                          r"(?:(?:leads?|led|leading|drains?|drained|draining|flows?|flowed|flowing|goes|went|runs?|ran|"
                          r"empties|emptied|feeds?|fed|discharges?|discharged|outlets?)\s+(?:directly\s+|eventually\s+)?"
                          r"(?:into|in\s+to|to)\s+|(?:impacts?|impacted|enters?|entered|joins?|joined|reaches|reached)\s+|"
                          r"(?:(?:is|are|was|were)\s+)?connect(?:s|ed)\s+(?:in)?to\s+)"
                          rf"{_ART}(?P<w>{REACHED_NAMED_WATER})", re.I)
# a verb whose subject is a water or a conduit says where that place drains, not what the waste reached: at the start
# of the clause ("The tributary flows into a private farm pond") or through a relative word ("a small creek that
# leads to a farm pond", "a branch that enters Kickapoo Creek"; a branch is a small stream)
PLACE_SUBJECT = re.compile(rf"^\W*(?:(?:the|this|that|a|an)\s+)?(?:[\w-]+\s+){{0,2}}?(?:{WATER_NOUN}|{_MORE_WATER}|"
                           rf"{CONDUIT}|{REACHED_NAMED_WATER}|branch(?:es)?)\s*$", re.I)
PLACE_RELATIVE = re.compile(rf"(?:{WATER_NOUN}|{_MORE_WATER}|{CONDUIT}|{REACHED_NAMED_WATER}|branch(?:es)?|"
                            r"drainage(?:\s+(?:area|way|path))?|"
                            r"drainageways?)[^\w]*(?:[\w-]+\s+){0,4}?"
                            r"(?:which|that|where)\s+(?:(?:is|was|are|were)\s+)?(?:then\s+|eventually\s+|also\s+)?$",
                            re.I)
# a clause that opens on a water or a conduit and its verb describes where that place goes, wherever the release verb
# comes later ("The tributary passes through a large wetland area prior to reaching the river")
PLACE_OPEN = re.compile(rf"^\W*(?:(?:the|this|that|a|an)\s+)?(?:[\w-]+\s+){{0,2}}?(?:{WATER_NOUN}|{_MORE_WATER}|"
                        rf"{CONDUIT}|{REACHED_NAMED_WATER}|branch(?:es)?)\s+(?:then\s+|also\s+|eventually\s+)?"
                        r"(?:pass(?:es|ed)?|flows?|flowed|runs?|"
                        r"ran|drains?|drained|leads?|led|goes|went|travels?|continues|continued|meanders?|crosses|"
                        r"crossed|winds|joins|joined|empties|emptied|feeds|fed)\b", re.I)
# a stream's or a ditch's own course after "where", "when", "as" or "while", the place's words on its way between
# ("The first location sampled was upstream of the complainant's property where a ditch crossing Example's property
# enters Water Hole Creek"); a branch is a small stream here
_PLACE_ON_ITS_WAY = r"(?:crossing|running|passing|along|through|across|on|from|that\s+crosses|which\s+crosses)"
PLACE_COURSE = re.compile(rf"\b(?:where|when|as|while)\s+(?:the|a|an|this|that|its|their)\s+(?:[\w-]+\s+){{0,2}}?"
                          rf"(?:{WATER_NOUN}|{_MORE_WATER}|{CONDUIT}|branch(?:es)?)\s+{_PLACE_ON_ITS_WAY}\s+"
                          r"[^,;]{1,60}?\s+$", re.I)
# a place named as the subject a bare predicate carries over from the part before it (_lead_of): a water, a branch or a
# conduit ("a branch that originates on Mr. Example's property and enters Kickapoo Creek"); a pond of the waste system
# is none (_POND: "The retention pond overflowed and entered Bear Creek" is the waste's release)
PLACE_LEAD = re.compile(rf"^\W*(?:(?:the|this|that|a|an|its|their)\s+)?(?:[\w-]+\s+){{0,2}}?"
                        rf"(?P<p>{WATER_NOUN.replace('ponds?', _POND, 1)}|{_MORE_WATER}|{CONDUIT}|branch(?:es)?)\s*,?\s*$",
                        re.I)
# what a structure of the waste system releases: a pond of the waste system that overflows, overtops, breaches,
# discharges, spills or leaks into a water is the waste's entry, never a place's course ("The holding pond overflowed
# into Bear Creek"; "The holding pond drains to Bear Creek" stays the pond's course)
STRUCTURE_RELEASE = re.compile(r"(?:overflow\w*|over-?top\w*|breach\w*|discharg\w*|spill\w*|leak\w*)\b", re.I)
SYSTEM_POND_BEFORE = re.compile(rf"{SYSTEM_POND}\s*,?\s*(?:(?:which|that)\s+)?"
                                r"(?:(?:has|had|have|was|were|is|are|been|also|then|eventually)\s+)*$", re.I)
# a person or an animal that goes somewhere is no waste reaching a water: "1:31 PM: I went to the stream at the
# crossing", "We went upstream to the Example Springs boat ramp down to Example Creek Marina", "cattle are entering the
# creek"; a waste named before the water keeps the entry ("The operator spilled manure into the creek")
ACTOR = re.compile(r"\b(?:I|we|he|she|they|staff|inspectors?|investigators?|officers?|deputy|sheriff|personnel|"
                   r"crews?|(?:the\s+)?(?:complainant|caller|owner|operator|farmer|manager)|"
                   r"(?-i:DNR|DEQ|EPD|TCEQ|MDE|DEP|EGLE|MPCA|IEMA|IDEM|KDHE|DEC|DOH|EPA|ADEQ|DOT)|"
                   r"cattle|cows?|calves|heifers?|steers?|hogs?|pigs?|swine|horses?|goats?|sheep|livestock|"
                   r"animals?|chickens?|turkeys?)\b", re.I)
ACTOR_VERB = re.compile(r"(?:went|go(?:es|ing)?|travel(?:l?ed|l?ing|s)?|got|enter(?:ed|s|ing)?|ran|run(?:s|ning)?)\b",
                        re.I)
WASTE_NAMED = re.compile(r"\b(?:manure|litter|slurry|effluent|lagoon|feces|fecal|waste\w*|sludge|run-?off|leachate|"
                         r"discharg\w*|spill\w*|releas\w*|material|liquid)\b", re.I)


# a person who follows or traces the flow goes where it goes: "The investigators ... followed the flow down to the
# tributary in question" says where they went, and the flow is the waste's only where its text names the waste before
# ("Landowner discovered manure leaving north pits ... Followed the flow to his private pond") or the part names it
# before the water ("followed the manure flow down to Bear Creek"): _water_reached
FOLLOWED = re.compile(r"\b(?:followed|follow|following|traced|trace|tracing|tracked|walked)\s+(?:the\s+|a\s+)?$", re.I)
ACTOR_BEFORE = re.compile(rf"{ACTOR.pattern}\s+(?:(?:then|also|later|first|again|had|have|has|were|was|are|is|been)\s+)*$",
                          re.I)


def _actor_moves(part: str, start: int, ws: int) -> bool:
    """Whether the release verb at start is a person or an animal going somewhere: the verb is one of going or entering
    (ACTOR_VERB), a person or an animal (ACTOR) stands right before it as its subject (an adverb or an auxiliary
    between: "I then went", "cattle are entering"), and no waste is named before the water (WASTE_NAMED)."""
    if not ACTOR_VERB.match(part, start):
        return False
    a = ACTOR_BEFORE.search(part[:start])
    if not a or re.search(r"\b(?:from|of|with|by)\s+(?:the\s+|a\s+|an\s+)?$", part[:a.start()], re.I):
        return False                    # "Water from the hogs ran into Bear Creek": the hogs are not the subject
    return not WASTE_NAMED.search(part[:ws])
# a finding after the water that it was not seen there ("Impact to Richland Creek not observed in this area")
NOT_SEEN = re.compile(r"\b(?:not|never)\s+(?:been\s+)?(?:observed|confirmed|found|seen|noted|documented)\b|"
                      r"\bunconfirmed\b", re.I)
# "no" as a number sign is no negation: "no" before a full stop, a digit or "#" ("RCS No. 1", "Lagoon No 3", "Pond
# No.#2"); a sentence's own closing "No." loses its full stop to clauses. Every negation list of these rules reads "no"
# so (_NO).
_NO = r"no(?![.#]|\s*[#\d])"
NEGATION = re.compile(rf"\b(?:{_NO}|not|never|nor|none|before|prevent\w*|without|avoid\w*|keep|kept)\b|n't", re.I)
# the water rules' own: NEGATION, "nothing" as what entered ("NOTHING REACHED THE NEARBY CREEK"; never "NOTHING DONE
# ABOUT AMOUNT THAT WENT DOWN TILE"), and "before" or "prior to" only directly before the entry verb, at most
# three words between ("placed a plug in the tile outlet to Example Creek prior to manure reaching the creek", "was
# contained before in reached any surface water"; never "Prior to DNR arrival, manure had flowed into Bear Creek" or
# "Before DNR arrived, manure entered Bear Creek")
# an act that stops or holds the waste: "before" or "prior to" after one is a denial ("was contained before in reached
# any surface water", "bermed ravine before getting to river"); with none it orders what happened ("The runoff flowed
# across a vegetated area before entering the unnamed tributary" says it entered)
_STOP_ACT = (r"\b(?:contain\w*|stop\w*|berm\w*|dam(?:s|med|ming)?|dik\w*|plug\w*|block\w*|shut\w*|recover\w*|"
             r"clean\w*|caught|catch\w*|prevent\w*|pump\w*|scrap\w*|absorb\w*|captur\w*)\b")
# water that evaporated or soaked in before it reached a water stopped short of it, where the stop verb governs the
# waste of its clause: the verb opens its clause or follows the clause's subject, with neither a comma nor another verb
# between it and "before" ("into the trench where they evaporated before reaching the creek"), and never a partitive
# subject, which says only part of it stopped ("The wastewater ran across the pasture, where some of it infiltrated,
# before entering Bear Creek" says it entered; "most of which evaporated before reaching the creek")
_PARTITIVE = (r"(?:some|part|parts|portion|portions|much|most|half|little|bit|amount|quantity|majority|fraction|share|"
              r"rest|remainder)")
_SELF_STOP = (rf"(?:^\W*|[,(:]\s*|(?<!\bof\s)\b(?:where|which|that|and|then|as|until|so|but|while|when)\s+)"
              rf"(?:(?!{_PARTITIVE}\b)[\w'’-]+\s+){{0,6}}?(?:evaporat\w*|infiltrat\w*|soak\w*)\b"
              rf"(?:\s+(?!(?:before|prior)\b)(?![\w'’-]+ed\b)(?!{RELEASE}\b)[\w'’-]+){{0,5}}?\s+(?:before|prior\s+to)")
NEGATION_W = re.compile(rf"\b(?:{_NO}|not|never|nor|none|prevent\w*|without|avoid\w*|keep|kept)\b|n['’]t|"
                        r"\bprohibit(?:s|ed|ing)?\s+(?:[\w-]+\s+){0,3}?from\b|"
                        rf"\bnothing\s+(?:[\w'-]+\s+){{0,2}}?(?:{RELEASE}|reach\w*|enter\w*)\b|"
                        rf"(?:{_STOP_ACT}[^.;\n]{{0,120}}?\b(?:before|prior\s+to)|{_SELF_STOP})\s+(?:[\w'-]+\s+){{0,3}}?"
                        rf"(?:{RELEASE}|reach\w*|enter\w*|get\w*|flow\w*|mak\w*)\b", re.I)
# rule 3: a hedge or an uncertainty either way; such a clause says neither yes nor no ("An unknown amount entered Coon
# Creek" is no hedge: the amount is unknown, not the entry; "May 5" is a date)
HEDGE = re.compile(r"\b(?:may(?!\s+\d)|might|could|can(?:not|'t|\s+not)\s+be\s+ruled\s+out|ruled\s+out|possibl[ey]|"
                   r"potential(?:ly)?|likely|likley|probabl[ey]|appear\w*|apparent(?:ly)?|seem\w*|thought|believed?|"
                   r"suspect\w*|(?:unknown|unclear|uncertain|undetermined)(?!\s+(?:amount|quantity|volume|number|"
                   r"gallons?|of\s+manure))|not\s+(?:sure|known|clear|certain|confirmed)|unconfirmed|unsure|"
                   rf"{IF}(?![&/])|whether|"
                   r"unable\s+to\s+(?:observe|see|determine|tell|confirm|verify|say)|"
                   r"check(?:ed|ing)?\s+for|to\s+(?:verify|determine|confirm|see\s+if)|threat)\b", re.I)
# the amount of what entered is unknown, not the entry ("The amount of wastewater that entered the creek is unknown", as
# "An unknown amount entered Coon Creek"): the words are no hedge of the entry (_hedged)
AMOUNT_UNKNOWN = re.compile(r"(?P<keep>\b(?:amount|quantity|volume|number\s+of\s+gallons)\s+of\s+(?:[^.;,]{0,80}?)\b"
                            r"(?:is|was|are|were|remains?|remained)\s+(?:still\s+|currently\s+)?)"
                            r"(?:unknown|unclear|undetermined|not\s+known)\b", re.I)


def _hedged(part: str) -> bool:
    """Whether a part hedges (HEDGE), the word that only says an amount is unknown left out (AMOUNT_UNKNOWN); any other
    hedge in the part still counts ("The amount of manure that may have entered the creek is unknown")."""
    return bool(HEDGE.search(AMOUNT_UNKNOWN.sub(lambda m: m.group("keep"), part)))
# what would, will or should happen, or what happens as a rule, is no record of what did: an entry is hedged when one
# of these words is its verb's own auxiliary ("during a rain event, it would flow into Lake Example", "Manure run-off
# will drain to ditch to Lake Example", "Manure typically runs into Bear Creek"), or when the entry is a noun ("the
# discharges", "unpermitted discharges") in a clause about the future ("Police will be sending me photos documenting
# unpermitted discharges into waters of the state"); never "We will issue an NOV because manure entered Bear Creek",
# "We would estimate that 500 gallons entered Bear Creek" or "it will continue to go into the river". A denial that
# would, should or could govern is none ("washwater from it would not make it wetland about a 100 yards away", "that
# should not affect fish taken out of the River"); "will not" keeps its denial ("HE FEEL THAT MANURE WILL NOT MAKE IT
# TO CREEK").
FUTURE = re.compile(r"\b(?:would|will|should)\b(?!\s+(?:still\s+)?continue)", re.I)
# "going to" before a verb is what is to come ("as if they are going to push it into the creek again", "Manure is going
# to flow into Bear Creek"); "going to Bear Creek" is where it went
GOING_TO = re.compile(rf"^go(?:es|ing)\s+to\s+(?!{_ART}{REACHED_WATER})(?!(?:the|a|an|this|that|its|their|his|her|any)\b)"
                      r"[a-z]+\b", re.I)
FUTURE_AUX = re.compile(r"(?:\b(?:would|will|should|could)\s+(?:not\s+)?(?:(?:have|be|still|also|then)\s+)*|"
                        r"\b(?:typically|usually|generally|normally|often)\s+)(?:\w+ly\s+)?$", re.I)
NOUN_BEFORE = re.compile(r"\b(?:a|an|the|any|unpermitted|permitted|illegal|several|two|three|ongoing|direct|these|those|"
                         r"of|no)\s+$", re.I)
# where water is, or where the waste is to go, is no denial ("No waterways are near enough to be impacted", "land-apply
# where it will not enter a waterway when the snow melts")
WHERE_WATER_IS = re.compile(r"\b(?:near|close)\s+enough\b|\bwhere\s+it\s+(?:will|would|does)\s+not\b|"
                            r"\bso\s+(?:that\s+)?it\s+(?:will|does)\s+not\b", re.I)
FUTURE_DENIAL = re.compile(r"\b(?:would|should|could)\s*(?:not|n't|never)\b|\b(?:would|should)\s+(?:\w+\s+){0,2}?"
                           r"(?:affect|impact|reach|enter|get|make|flow)\w*\b", re.I)
# rule 2: a statement of what was or was not observed is no denial ("No surface waters were observed to be impacted",
# "no visible manure was seen in the creek"); nor is what was meant to be done ("to contain manure before it reached
# the pond", "to prevent manure from entering a dry creek")
OBSERVED = re.compile(r"\b(?:observ\w*|seen|see|saw|notic\w*|not(?:e|ed|ing)|visibl[ey]|evidence|evident|detect\w*|"
                      r"witness\w*|found|indications?|signs?\s+of)\b", re.I)
PURPOSE = re.compile(r"\bto\s+(?:contain|prevent|keep|stop|block|avoid|protect|catch)\b", re.I)
# rule 1: a clause is cut at its contrast words (CONTRAST) and at an "and" that opens a clause of its own (a verb
# follows before any relative word): "did not enter Mud Creek and instead reached Bear Creek", "No fish kill was
# observed and manure reached Bear Creek"; "Mud Creek and Bear Creek" or "into a ditch, and an unnamed tributary to
# the Rock River" stay whole
CONTRAST = re.compile(r"\s*,?\s*\b(?:but|however|although|though|whereas|(?<!not\s)yet|instead(?!\s+of))\b\s*,?\s*",
                      re.I)
AND = re.compile(r"\s*,?\s*\band\b\s*", re.I)
CLAUSE_VERB = re.compile(r"\b(?:was|were|is|are|has|have|had|did|does|will|would|may|might|could|can|should|"
                         r"entered|enters|reached|reaches|flowed|ran|went|goes|made|got|impacted|affected|spilled|"
                         r"leaked|released|discharged|drained|seeped|traveled|travelled|washed|ended|appeared|appears|"
                         r"seemed|seems|observed|stated|reported|said|indicated|resulted|caused|contained|remained|"
                         r"pooled|stopped|confirmed|found|noted)\b", re.I)
RELATIVE = re.compile(r"\b(?:which|that|where|who)\b", re.I)
# the verbs of a finding: what staff saw, measured or confirmed
FINDING_VERB = re.compile(r"\b(?:observed|observes|noted|notes|found|finds|documented|confirmed|discovered|detected|saw|"
                          r"sees|witnessed|verified|determined|learned|measured|sampled|photographed|identified|"
                          r"revealed|showed|traced)\b", re.I)
# rule 4: the material that entered: the last material named before the water ("Diesel entered Bear Creek", "The diesel
# spill entered Bear Creek", "Manure tanker leaked diesel into the creek" are another material's; "Diesel and manure
# entered Bear Creek" is manure's); words that name no material count when the spill holds manure
MATERIAL_WORD = re.compile(r"\b(?:(?P<farm>manure|litter|slurry|effluent|lagoon|feces)|(?P<other>diesel|fuel|gasoline|"
                           r"gas|oil|hydraulic|antifreeze|coolant|milk|whey|silage|fertili[sz]er|anhydrous|ammonia|"
                           r"pesticides?|herbicides?|chemicals?))\b", re.I)
# the mover's own (_mover): MATERIAL_WORD with the hose bib and the water line, which carry clean water ("an obvious
# leak in a hose bib that was running ... into an unnamed tributary"), and a material word before a kind of water read
# as a water's name ("Oil Creek")
MOVER_WORD = re.compile(r"\b(?:(?P<farm>manure|litter|slurry|effluent|lagoon|feces)|(?P<other>diesel|fuel|gasoline|"
                        r"gas|oil|hydraulic|antifreeze|coolant|milk(?!\s*(?:barns?|parlou?rs?|house|rooms?|center)\b)|whey|silage|fertili[sz]er|anhydrous|ammonia|"
                        r"pesticides?|herbicides?|chemicals?)|(?P<clean>hose\s+bibs?|(?:fresh|well)\s*water(?:\s*lines?)?|"
                        r"water\s*lines?)|(?P<soil>sediments?|silt|soils?|mud|dirt|topsoil))\b"
                        rf"(?!\s+{NAMED_KIND}\b)", re.I)
# storm water or rain water named as what moved, with no waste named before it, is not the waste ("There was also
# evidence of storm water travelling to the creek from the roadway ditches"); bare "runoff" is not read so, nor water
# that a word of colour, smell or contamination qualifies ("noted dark water running in the roadway ditch flowing into
# an un-named creek"); plain water as the clause's subject is (BARE_WATER)
STORM_MOVER = re.compile(r"\b(?:(?:storm|rain|flood)\s*-?\s*waters?|stormwater|rainwater|snow\s*melt)\b", re.I)
# storm water from a lot, a yard or a pen, or that an animal word qualifies, is the lot's runoff: waste ("Storm water
# from the open feedlot ran into Bear Creek", "Rain water from the cattle lot flowed into Bear Creek")
LOT_WORD = re.compile(rf"\b(?:feedlots?|lots?|yards?|barnyards?|pens?|confinements?|barns?|{'|'.join(_ANIMAL_ALT.values())})\b",
                      re.I)
# plain water as the subject of what moved, with no waste named in its part, is no release of waste ("Water was still
# flowing to the stream", "the water from the open sluice gate flows to an unnamed ditch and enters Water Hole Creek",
# "A small amount of water was discharging ... into Water Hole Creek"); never water that a word of colour, smell or
# contamination qualifies ("Noted dark water running in the roadway ditch ...", "Contaminated water flowed ..."), water
# with a waste, another material, a lot, a barn, an animal, the operation or its waste system named in its part ("Water
# from the hog barn flowed into Bear Creek", "Waters from the farm flowed ...", "Water was observed spilling around a
# tailwater control structure"), water in a word of its own ("Wastewater", "Tailwater"), or "the water" alone, which is
# the water already named ("The discharged water flowed ... The water flowed into an unnamed tributary")
BARE_WATER = re.compile(r"^\W*(?:(?:when|while|once|as|if|after|then|and)\b[^,]{0,30},\s*)?"
                        r"(?:(?:(?:some|a|an|any|small|large|little|clear|clean|fresh|more|amount|amounts|quantity|"
                        r"volume|of|still|also)\s+)*waters?|(?:the|this|that)\s+(?:(?:clear|clean|fresh)\s+)?waters?"
                        r"(?=\s+(?:from|out\s+of|at|in|through)\s))"
                        r"(?:\s+(?:from|out\s+of|at|in|through)\s+[^,;]{1,60}?)?\s*$", re.I)
WATER_QUALIFIED = re.compile(r"\b(?:dark|black|brown|discolou?r\w*|colou?r(?:ed|s)?|murky|turbid|cloudy|milky|foul|"
                             r"odou?r\w*|smell\w*|stench|contaminat\w*|pollut\w*|green\w*|gr[ae]y|dirty|nasty|septic|"
                             r"sewage|reddish|red|tinted|stained|sheen|foam\w*|scum|tail\s*-?\s*waters?|"
                             r"(?:wash|process)\s*-?\s*waters?|retention\s+control|(?-i:RCS|LMU)s?|irrigat\w*)\b", re.I)
# a place of the waste system: water from one is the waste's ("Water was overflowing from the holding pond into Bear
# Creek", "Water from the playa lake was discharging into Bear Creek", "Water was flowing out of the pit into Bear
# Creek", "Water from the milking parlor ran into Bear Creek"); never a borrow, gravel, sand, caliche or rock pit
WASTE_PLACE = re.compile(rf"{SYSTEM_POND}|\b(?:(?<!borrow\s)(?<!gravel\s)(?<!sand\s)(?<!caliche\s)(?<!rock\s)pits?|"
                         r"playas?|(?:milk(?:ing)?\s+)?parlou?rs?|free\s*-?\s*stalls?|compost\w*|silage|lagoons?)\b",
                         re.I)


def _bare_water(subject: str, part: str) -> bool:
    """Whether subject (the words of a clause before its verb) is plain water and its part names no waste, other
    material, lot, animal, operation, place of the waste system or word of colour, smell or contamination
    (BARE_WATER, WASTE_PLACE)."""
    if not BARE_WATER.match(subject or ""):
        return False
    farm_or_other = any(m.group("farm") or m.group("other") for m in MOVER_WORD.finditer(part))
    return not (farm_or_other or RUNOFF_WASTE.search(part) or LOT_WORD.search(part) or WATER_QUALIFIED.search(part)
                or WASTE_PLACE.search(part) or re.search(rf"\b{OPERATION_NOUN}\b", part, re.I))
# mud or silt tied to a barnyard, a feedlot, a lot or a pen: the lot word before it ("barnyard mud", "feedlot silt") or
# after "from", "off", "out of" or "of" in its part ("Mud from the barnyard", "Silt ... from the feedlot"); sediment
# from any other place stays another material ("Sediment from the construction pad", "sediment from the corral")
_LOT = r"(?:barn\s*yards?|feed\s*lots?|(?:(?!parking\b)[\w-]+\s+)?lots?(?!\s+of\b)|(?:[\w-]+\s+)?pens?)"
SOIL_OF_LOT = re.compile(rf"\b{_LOT}\s+(?:silt|mud)\b|"
                         rf"\b(?:from|off|out\s+of|of)\s+(?:(?:the|a|an|this|that|its|their|his|her)\s+)?"
                         rf"(?:[\w-]+\s+){{0,2}}?{_LOT}\b", re.I)
DISTANCE = re.compile(r"(?:\d[\d,.]*\s*(?:'|feet|foot|ft|yards?|yds?|miles?|mi)\.?(?:\s+(?:to|from|of))?|\bnear(?:by)?|"
                      r"\bfrom|\bof|\bdry|\b(?:due|next|close|adjacent|up|according)\s+to|"
                      r"\btoward(?:s)?|\balong|\bbeside|\babove|\bbelow|\bupstream|\bdownstream)\s*$", re.I)
# rule 2: a qualifier of knowledge, expectation or time anywhere in its clause makes "no impacts to <water>" no denial
# ("no impacts to waterways expected", "... anticipated", "... observed", "... apparent", "At this time no impacts to
# waterways", "Currently no impacts to surface water", "no known Bear Creek impacts")
IMPACT_QUALIFIER = re.compile(r"\b(?:expected|anticipated|foreseen|predicted|observed|apparent(?:ly)?|evident|known|"
                              r"noted|identified|reported|documented|detected|seen|found|visible|yet|so\s+far|"
                              r"current(?:ly)?|present(?:ly)?|now|today|initial(?:ly)?|preliminary|"
                              r"at\s+(?:this|that|the|present)(?:\s+(?:time|moment|point))?)\b", re.I)
# rule 2: the plain denials; the water denied is the group w
STATED_NONE =[re.compile(p, re.I) for p in (
    # "No waterbodies or tile intakes impacted", "No intakes or other waters of the state were reportedly impacted",
    # "No direct surface waters impacted"; never "No water or tile intakes nearby" (where water is, not what it got)
    rf"\b{_NO}\s+(?:(?:[\w,]+\s+){{1,2}}(?:or|and|nor)\s+)?(?:other\s+|direct\s+)*(?P<w>{REACHED_WATER_NOUN})[^.;\n]{{0,50}}?"
    r"\b(?:impacted|affected|involved|reached|entered|threatened)\b",
    # "No water was impacted", "no waters involved": a bare "water" only with the verb right after it ("no water in the
    # ditch" says nothing about a water reached)
    rf"\b{_NO}\s+(?:(?:[\w,]+\s+){{1,2}}(?:or|and|nor)\s+)?(?:other\s+|direct\s+)*(?P<w>waters?)\s+(?:(?:was|were|or|and|nor)\s+"
    r"(?:[\w ]{0,25}?\s)?)?(?:impacted|affected|involved|reached|threatened)\b",
    # "No manure entered a water of the state", "No manure reached a water of the state", "No manure from RCS No. 1
    # reached Bear Creek"
    rf"\b(?:{_NO}|none\s+of)\s+(?:(?:\w+|no\.)\s+){{0,6}}?(?:entered|reached|impacted|affected|made\s+(?:it|its\s+way)\s+"
    rf"(?:in)?to|"
    rf"got\s+(?:in)?to|went\s+(?:in)?to|flowed\s+(?:in)?to)\s+{_ART}(?P<w>{REACHED_WATER})",
    # "did not reach any surface water or drains", "did not reach Bear Creeek", "was contained before in reached any
    # surface water", "bermed ravine before getting to river"
    rf"\b(?:did\s*n[o']?t|does\s*n[o']?t|was\s+not|were\s+not|has\s+not|have\s+not|never|not|"
    rf"(?:{_STOP_ACT}[^.;\n]{{0,120}}?\b(?:before|prior\s+to)|{_SELF_STOP})\s+(?:it\s+|in\s+)?)"
    rf"\s*(?:\w+\s+){{0,2}}?(?:reach|enter|impact|affect|get|go|flow|make\s+it)\w*\b[^.;\n]{{0,25}}?(?P<w>{REACHED_WATER})",
    # "Bear Creek was not impacted", "The pond was never reached"
    rf"(?P<w>{REACHED_WATER})\s+(?:was|were|has|have|had|is|are)\s+(?:not|never)\s+(?:been\s+)?"
    r"(?:impacted|affected|reached|entered)\b",
    # "Manure was stopped short of Bear Creek"
    rf"\bstopped\s+short\s+of\s+{_ART}(?P<w>{REACHED_WATER})",
    # "Staff prevented manure from entering Bear Creek" (done, not meant: "to prevent" is PURPOSE)
    rf"\bprevented\s+(?:[\w-]+\s+){{0,4}}?from\s+(?:entering|reaching|getting\s+(?:in)?to|flowing\s+(?:in)?to|"
    rf"going\s+(?:in)?to)\s+{_ART}(?P<w>{REACHED_WATER})",
    # a measured denial: "field NH3-N tests did not show contamination from this release to the drainage way, creek or
    # Example River" (a test or a sample, never what was only not seen)
    rf"\b(?:tests?|samples?|sampling|screening|results?|readings?)\b[^.;\n]{{0,30}}?\b(?:did\s*n[o']?t|do\s*n[o']?t|"
    rf"does\s*n[o']?t)\s+show\s+(?:any\s+)?(?:contamination|impacts?|manure|ammonia|pollution)\b[^.;\n]{{0,60}}?"
    rf"(?P<w>{REACHED_WATER})",
)]
# a denial that the waste was stopped before the water, the act that stopped it named: it outranks a coded medium
# ("Staff ... placed a plug in the tile outlet to Example Creek prior to manure reaching the creek"; never "The runoff
# flowed across a vegetated area before entering the unnamed tributary", which says it entered)
STOPPED = re.compile(r"\b(?:plug\w*|berm\w*|dam(?:s|med)?|dik\w*|block\w*|shut|contain\w*|stopped|prevented)\b"
                     r"[^.;]{0,120}?\b(?:prior\s+to|before)\b|\bstopped\s+short\b|\bprevented\b", re.I)
# rule 2: the impact denials, read strictly (denials_in): "No impacts to waterways", "NO IMPACT TO SURFACE WATER", "no
# impact on Bear Creek" ("no" right before the impact; never "no impact to wells", not a water), "no waterway impacts",
# "no surface water impacts"; none in a clause that holds a qualifier of knowledge, expectation or time anywhere
# (IMPACT_QUALIFIER: "At this time no impacts to waterways", "NO KNOWN BEAR CREEK IMPACTS"), that asks ("No impacts to
# waterways?") or that negates the denial ("It is not true that there were no impacts to waterways": IMPACT_NEGATED);
# and a farm-waste entry to a water anywhere in the record wins over it (water_reached)
IMPACT_NONE = [re.compile(p, re.I) for p in (
    rf"\b{_NO}\s+impacts?\s+(?:to|on)\s+{_ART}(?P<w>{REACHED_WATER})",
    rf"\b{_NO}\s+{_ART}(?P<w>{REACHED_WATER})\s+impacts?\b",
)]
IMPACT_NEGATED = re.compile(r"\b(?:not|never|untrue|false|nor)\b|n't", re.I)
CLAUSE =re.compile(r"[.;\n]+(?:\s|$)|\n")
GENERIC_WATER = re.compile(r"^(?:waters?|surface\s+waters?|waters?\s+of\s+the\s+state|wos|water\s*bod(?:y|ies)|"
                           r"receiving\s+waters?|waters?\s+of\s+the\s+(?:united\s+states|u\.?\s?s\.?)|wotus|"
                           r"waterbod(?:y|ies)|waterways?|water\s*ways)$", re.I)

# ---------------------------------------------------------------- a drain entered, by fixed words (Drain entered)
# the drains whose entry is a basis to trace the record from its point: a tile intake or inlet, a tile line, a drain
# tile, an intake, a storm drain or storm sewer (a narrowed CONDUIT: never a road or field ditch, a ravine, a culvert, a
# dry creek bed or a grassed waterway, and never a tile outlet, where a tile empties)
DRAIN = (r"(?:(?:(?:field\s+|drainage\s+|surface\s+|open\s+)?tile\s+(?:intakes?|inlets?|lines?|drains?)|"
         r"drain(?:age)?\s+tiles?|field\s+tiles?|tiles?|(?:surface\s+|field\s+)?intakes?|"
         r"storm\s+(?:drains?|sewers?|inlets?))\b(?!\s+(?:lines?\s+)?outlets?\b))")
# the waste went into one: "Manure entered intake" [219712], "ended up in the waterway and tile intake" [218609]
DRAIN_ENTRY = re.compile(rf"\b(?:{RELEASE}\b{_GAP}\b(?:into|in\s+to|to|in|down)|reached|entered|enters?)\s+{_COORD}"
                         rf"{_ART}(?P<c>{DRAIN})", re.I)
# the waste found in one: "Manure was found in the tile", "manure observed in the intake" (the water rules' REACH_SEEN)
DRAIN_SEEN = re.compile(rf"\b(?:observed|found|seen|present|visible|detected|noted)\s+(?:in|within)\s+{_ART}"
                        rf"(?P<c>{DRAIN})", re.I)
# a drain that is the subject of what follows says where it is, not what the waste entered ("... and an intake was
# nearby")
DRAIN_SUBJECT = re.compile(r"^\s*(?:was|were|is|are|located|lies|sits|nearby|present)\b", re.I)
# a finding after the drain that denies the entry: the water rules' NOT_SEEN, a bare answer "No" ("Manure reached
# the intake? No.") and "not reached" ("the intake was not reached")
DRAIN_AFTER = re.compile(rf"{NOT_SEEN.pattern}|^\W*\?\s*(?:{_NO}|none)\b|^\W*(?:-|:)\s*(?:{_NO}|none)\b|"
                         r"\b(?:not|never)\s+(?:been\s+)?(?:reached|entered|impacted|affected)\b", re.I)
_DRAINS = rf"(?:{DRAIN}|drains?\b)"
# the words that name the waste in a denial (a DRAIN_NONE group x must hold one)
_WASTE_WORDS = r"manure|litter|slurry|effluent|lagoon|feces|waste\w*|spill\w*|release[sd]?|discharge[sd]?|material"
DRAIN_WASTE = re.compile(rf"\b(?:{_WASTE_WORDS})\b", re.I)
# a tile's or a drain's outlet, the whole phrase, masked before any drain is matched (where a tile empties, never an
# entry): "tile drain outlet", "tile's outlet", "tile line outlet", "field tile outlet", "outlet of the drain tile"
DRAIN_OUTLET = re.compile(r"\b(?:(?:field|drain(?:age)?|surface|storm)\s+)?(?:tiles?|drains?|sewers?)"
                          r"(?:\s+(?:lines?|drains?|mains?|tiles?))?(?:['’]s?)?\s+outlets?\b|"
                          r"\boutlets?\s+(?:of|from)\s+(?:(?:the|a|an)\s+)?(?:(?:field|drain(?:age)?|storm)\s+)?"
                          r"(?:tiles?|drains?|sewers?)(?:\s+(?:lines?|drains?|mains?|tiles?))?\b", re.I)
# a later part or the next sentence that withdraws an entry, its subject the entry itself: "but this was not
# confirmed", "although that could not be verified", "This was not confirmed." (never "but it was not observed in the
# creek", a finding about another place)
DRAIN_QUALIFIED = re.compile(r"^\W*(?:this|that|which|it|the\s+(?:entry|report|claim))\s+(?:[\w']+\s+){0,3}?"
                             r"(?:not|n't|never)\s+(?:been\s+|be\s+)?(?:confirmed|verified|substantiated|established|"
                             r"observed|seen|documented)\b(?!\s+(?:in|at|on|near|within)\b)|"
                             r"^\W*(?:this|that|which|it)\s+(?:[\w']+\s+){0,2}?un(?:confirmed|verified|substantiated)\b",
                             re.I)
# the auxiliaries, negations and modals after a clause's subject, carried with it to a shared predicate ("Manure has
# not spilled and entered the intake", "Manure may have overflowed and entered the intake")
AUX_CHAIN = re.compile(r"(?:(?:has|have|had|did|does|do|was|were|is|are|will|would|shall|should|may|might|could|can|"
                       r"must|not|never)\b\s*|n't\s*)+", re.I)
# the plain denials of waste reaching or entering a drain, in any clause; one wins over an entry anywhere on the page
# (the water rules' STATED_NONE with a drain for the water)
DRAIN_NONE = [re.compile(p, re.I) for p in (
    # "No waterbodies or tile intakes impacted" [210370], "No tile intakes were impacted"
    rf"\b{_NO}\s+(?:(?:[\w,]+\s+){{1,2}}(?:or|and|nor)\s+)?(?:other\s+|direct\s+)*{_DRAINS}[^.;\n]{{0,50}}?"
    r"\b(?:impacted|affected|involved|reached|entered|threatened)\b",
    # "The sheriff stated no manure made it to the intake" [219270], "No manure entered the ditch and then entered
    # the tile", "No manure was found in the tile", "no manure observed in the intake" (the words after "no" name the
    # waste, DRAIN_WASTE: "No fish were found in the tile" denies nothing)
    rf"\b(?:{_NO}|none\s+of)\s+(?P<x>(?:(?:[\w-]+|no\.)\s+){{0,6}}?)(?:entered|reached|impacted|affected|made\s+(?:it|its\s+way)"
    rf"\s+(?:in)?to|got\s+(?:in)?to|went\s+(?:in)?to|ran\s+(?:in)?to|flowed\s+(?:in)?to|(?:(?:was|were)\s+)?"
    rf"(?:observed|found|seen|present|visible|detected|noted)\s+(?:in|within))\s+{_ART}{_DRAINS}",
    # "Manure was not found in the tile", "manure wasn't observed in the intake"
    rf"(?P<x>\b(?:{_WASTE_WORDS})\b[^.;\n]{{0,40}}?)\b(?:was|were|is|are|has|have|had)\s*(?:not|never|n't)\s+"
    rf"(?:been\s+)?(?:observed|found|seen|present|visible|detected|noted)\s+(?:in|within)\s+{_ART}{_DRAINS}",
    # "did not reach any surface water or drains" [211772], "was contained before it reached the intake"
    rf"\b(?:did\s*n[o']?t|does\s*n[o']?t|was\s+not|were\s+not|has\s+not|have\s+not|never|not|before\s+(?:it\s+|in\s+)?)"
    rf"\s*(?:\w+\s+){{0,2}}?(?:reach|enter|impact|affect|get|go|flow|make\s+it)\w*\b[^.;\n]{{0,25}}?{_DRAINS}",
    # "the intake was not reached", "Tile intakes were not impacted"
    rf"{_DRAINS}\s+(?:was|were|has|have|had|is|are)\s+(?:not|never)\s+(?:been\s+)?"
    r"(?:impacted|affected|reached|entered)\b",
    # "Manure was stopped short of the intake", "Staff prevented manure from entering the intake"
    rf"\bstopped\s+short\s+of\s+{_ART}{_DRAINS}",
    rf"\bprevented\s+(?:[\w-]+\s+){{0,4}}?from\s+(?:entering|reaching|getting\s+(?:in)?to|flowing\s+(?:in)?to|"
    rf"going\s+(?:in)?to)\s+{_ART}{_DRAINS}",
)]
# what is not the waste when it is what entered a drain and no waste is named with it (_mover's water): storm water,
# rain, runoff that no animal or lot word qualifies ("Storm water entered the intake", "Runoff from the road ...")
WATER_MOVER = re.compile(r"\b(?:(?:storm|rain|flood|surface)\s*-?\s*waters?|stormwater|rainwater|rain(?:fall)?|"
                         r"snow\s*melt|waters?|(?P<runoff>run-?off))\b", re.I)
# runoff that an animal or a lot names is the waste's ("feedlot runoff", "dairy runoff", "hog lot runoff")
RUNOFF_OF = re.compile(rf"\b(?:{'|'.join(_ANIMAL_ALT.values())}|lots?|yards?|barnyards?|manure)\s+$", re.I)


# A full stop after an abbreviation joins the words after it only where the abbreviation plainly belongs to them
# (abbreviation_joins); anywhere else it ends the sentence, because a sentence joined to the next one wrongly carries
# its negation over ("No water was impacted on Main St. Manure entered Bear Creek." is two sentences, the second an
# entry). The joins:
#   - a title before a capitalised name: "Mr.", "Mrs.", "Ms." ("Mr. Smith reported ...");
#   - "St." as Saint and "Dr." as the title: before a capitalised name and not after a capitalised word or a number
#     ("reached St. Mary's Creek", "Dr. Smith reported ..."); after a capitalised word or a number they are Street and
#     Drive ("on Main St. Manure ...", "at 100 5th St. No ...", "near Oak Dr. Manure ...", "at 12 Mill Dr. No ...");
#   - "No." before a digit ("Lagoon No. 2"); "approx." and "est." before a digit or a lower-case word;
#   - a single capital initial before a capitalised surname ("J. Smith"), unless words come before the initial in its
#     sentence and the capitalised word opens a clause of its own, a verb within the three words after it ("reported
#     by J. Manure entered the creek" is two sentences);
#   - "Rd.", "Ave.", "Hwy.", "Co.", "Inc.", "Jr.", "Sr." before a lower-case word or a digit ("Hwy. 20", "Smith Farms
#     Inc. of Ames"); before a capitalised word they end the sentence ("owned by Smith Farms Inc. No water was
#     impacted." is two sentences).
# The case is read as the source wrote it: a reading copy of a text in capitals (normalise_caps) is cut where the text
# itself is, so the two always cut alike; in a text in capitals every word is capitalised and no word is lower case.
TITLE = re.compile(r"\b(?:mr|mrs|ms)$", re.I)
SAINT = re.compile(r"\b(?:st|dr)$", re.I)        # Saint or Street, Doctor or Drive
NUMBER_MARK = re.compile(r"\bno$", re.I)
ABOUT = re.compile(r"\b(?:approx|est)$", re.I)
ADDRESS = re.compile(r"\b(?:rd|ave|hwy|co|inc|jr|sr)$", re.I)
INITIAL = re.compile(r"(?<![\w'’.-])[A-Z]$")
NEXT_WORD = re.compile(r"\S+")


def abbreviation_joins(before: str, after: str) -> bool:
    """Whether a full stop between before (the sentence so far, up to the stop) and after (the rest of the line)
    joins them (the rules in the comment above); False cuts."""
    nxt = NEXT_WORD.match(after)
    if not nxt:
        return False
    first = nxt.group(0)[0]
    upper, lower, digit = first.isupper(), first.islower(), first.isdigit()
    if TITLE.search(before):
        return upper
    if SAINT.search(before):
        prev = re.search(r"(\S+)\s+(?:st|dr)$", before, re.I)
        return upper and not (prev and (prev.group(1)[0].isupper() or re.search(r"\d", prev.group(1))))
    if NUMBER_MARK.search(before):
        return digit
    if ABOUT.search(before):
        return digit or lower
    if ADDRESS.search(before):
        return digit or lower
    if INITIAL.search(before):
        if not upper:
            return False
        opens = re.match(rf"\S+\s+(?:\S+\s+){{0,2}}?(?:{CLAUSE_VERB.pattern}|{RELEASE})\b", after, re.I)
        return not (before[:-1].strip() and opens)
    return False


def clauses(text: str) -> list[str]:
    """The sentences of a text: split at a full stop or semicolon followed by a space or the end, and at line breaks
    ("Hwy 92 & 1" stays whole). A full stop after an abbreviation followed by a space on the same line ends no
    sentence where abbreviation_joins says the abbreviation belongs to the words after it: "Manure from Mr. Jones'
    farm entered Bear Creek." is one sentence, "No water was impacted on Main St. Manure entered Bear Creek." two. A
    reading copy (normalise_caps) is cut where the text it was copied from is."""
    t, out, cur = str(text or ""), [], 0
    src = getattr(text, "source", None)
    ref = src if isinstance(src, str) and len(src) == len(t) else t
    for m in CLAUSE.finditer(t):
        cut = m.group(0)
        if cut[0] == "." and len(cut) == 2 and cut[1] in " \t":
            line_end = ref.find("\n", m.end())
            if abbreviation_joins(ref[cur:m.start()], ref[m.end():] if line_end < 0 else ref[m.end():line_end]):
                continue
        out.append(t[cur:m.start()])
        cur = m.end()
    out.append(t[cur:])
    return [c.strip() for c in out if c and c.strip()]


def parts(sentence: str) -> list[str]:
    """Rule 1: a sentence cut at its contrast words and at each "and" that opens a clause of its own: a verb follows
    it before any relative word. An "and" after a clause that opens with "no" and before a bare verb stays ("No manure
    entered the ditch and reached the creek": the "no" holds for both)."""
    out = []
    for piece in CONTRAST.split(sentence):
        cur, pos = 0, 0
        for m in AND.finditer(piece):
            if m.start() < pos:
                continue
            nxt = piece[m.end():]
            stop = AND.search(nxt)
            head = nxt[:stop.start()] if stop else nxt
            rel = RELATIVE.search(head)
            head = head[:rel.start()] if rel else head
            verb = CLAUSE_VERB.search(head)
            bare = bool(verb) and not head[:verb.start()].strip(" ,")
            # a "no" that opens the clause, or "no evidence" (sign, indication) before the "and", holds for a bare
            # verb after it: "there was no evidence the litter had reached the road ditch and entered any waters of
            # the State" stays one clause
            # (never where a verb of finding follows: "Staff found no evidence of runoff from the field and noted manure
            # entering Bear Creek" is two clauses)
            held = re.match(rf"^\W*(?:{_NO}|none)\b", piece[cur:m.start()], re.I) or (
                re.search(r"\bno\s+(?:evidence|signs?|indications?)\b", piece[cur:m.start()], re.I) and
                not (verb and FINDING_VERB.match(head, verb.start())))
            # the words before the "and" with no verb of their own are a subject joined to the next ("Manure from the
            # barn and water from the hose bib ran into Bear Creek" is one clause)
            lead = piece[cur:m.start()]
            joined = "," not in m.group(0) and \
                not re.search(rf"{CLAUSE_VERB.pattern}|\b{RELEASE}\b|\b\w+ed\b|\b(?:came|went|saw|ran)\b", lead, re.I)
            if verb and not (bare and held) and not joined:
                out.append(piece[cur:m.start()])
                cur = m.end()
            pos = m.end()
        out.append(piece[cur:])
    out = [re.sub(r"^(?:and\s+)+|(?:\s*,?\s*\band)+$", "", p.strip(" ,"), flags=re.I) for p in out]
    return [p for p in out if p]


def _named(w: str) -> str | None:
    """The named water of a matched water text ("Four Mile Creek", "Unnamed Tributary to Roberts Creek"), or None for
    a water with no name ("a water of the state", "the creek")."""
    m = REACHED_NAMED_CASE.search(w)
    if not m:
        return None
    return re.sub(r"^(?:the|a|an)\s+", "", m.group(0).strip(), flags=re.I)


def _head(w: str) -> str:
    """The kind of water a water text is, spellings joined: "Bear Creek" and "the creek" -> creek, "tributary of Bear
    Creek" and "a trib" -> tributary, "a water of the state" -> water."""
    t = re.sub(r"^(?:the|a|an)\s+", "", w.strip().lower())
    if re.match(r"^(?:un-?named\s+)?(?:tributar|tribuar|trib\b|trib\.|ut\b)", t):
        return "tributary"
    if GENERIC_WATER.match(t) or (re.search(r"\bwaters?\b", t) and not _named(w)):
        return "water"                  # a name that holds the word keeps its kind ("Water Hole Creek" is a creek)
    first = re.match(r"(bayou|lake)\s+(?!.*\b(?:creek|creeek|crick|river|pond|branch|run|slough|reservoir|brook|fork|"
                     r"marsh|bayou|canal|drain)$)", t)
    if first:
        return first.group(1)           # a name after its kind ("Bayou Teche")
    last = re.findall(r"[a-z]+", t)[-1]
    last = {"creeek": "creek", "crick": "creek", "creeeks": "creek", "cricks": "creek"}.get(last, last)
    return re.sub(r"(?<!s)s$", "", last)


def _conduit(c: str) -> str:
    """The kind of conduit: ditch, intake, tile, drain (a storm drain or sewer), culvert, waterway, ravine, gully,
    swale."""
    t = c.lower()
    for k in ("ditch", "intake", "inlet", "tile", "drain", "storm", "sewer", "culvert", "waterway", "ravine", "gull",
              "swale"):
        if k in t:
            return {"inlet": "intake", "gull": "gully", "storm": "drain", "sewer": "drain"}.get(k, k)
    return t


def _norm(name: str) -> str:
    """A name for comparing: no article, one case, the field notes' spellings joined ("Bear Creeek" is "Bear Creek")."""
    t = re.sub(r"[\s-]+", " ", re.sub(r"^(?:the|a|an)\s+", "", name.strip().lower()))
    return re.sub(r"\b(?:creeek|crick)\b", "creek", re.sub(r"\btribuary\b", "tributary", t))


def _one_letter_apart(a: str, b: str) -> bool:
    """Whether two words differ by one letter added, dropped or changed."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def near_same_name(a: str, b: str) -> bool:
    """Whether two water names are one name spelt two ways: the same kind and the same words but one, which differs
    from its counterpart by a single letter and is five letters or more ("DANUSER CREEK" and "DANEUSER CREEK"; never
    "Bear Creek" and "Beer Creek")."""
    x, y = _norm(a).split(), _norm(b).split()
    if len(x) != len(y) or not x or x[-1] != y[-1]:
        return False
    diff = [(p, q) for p, q in zip(x, y) if p != q]
    return len(diff) == 1 and min(len(diff[0][0]), len(diff[0][1])) >= 5 and _one_letter_apart(*diff[0])


def distinct_names(names) -> list[str]:
    """The names, each once: a name already taken or spelt one letter apart from one (near_same_name) is left out."""
    out = []
    for n in names:
        if n and n not in out and not any(near_same_name(n, o) for o in out):
            out.append(n)
    return out


def _same(a: tuple, b: tuple) -> bool:
    """Whether two waters (name or None, kind) may be the same water: the same name, or the same kind where either
    has no name. A tributary is a water of its own: "tributary of Bear Creek" is never "Bear Creek" (rule 6)."""
    if a[0] and b[0]:
        return _norm(a[0]) == _norm(b[0])
    return a[1] == b[1]


def _mover(before: str, water: bool = False, part: str | None = None) -> str:
    """'farm' or 'other': the last material named before the water (rule 4; MOVER_WORD); 'farm' when none is named;
    clean water named after the waste leaves the waste the mover. Storm water or rain water named before the water
    with no material, waste, lot or animal named is 'other' (STORM_MOVER, LOT_WORD). With water (the drain rule), water that
    is the clause's subject with no waste named is 'other' too: storm water, rain, runoff that no animal or lot word
    qualifies (WATER_MOVER: "Storm water entered the intake"; never "The tanker rolled near the water and ..."); a
    waste or another material named anywhere before decides as rule 4 does. part, the whole part: soil, mud or silt
    its part ties to a barnyard, a feedlot, a lot or a pen is the waste's load (SOIL_OF_LOT), and plain water as the
    clause's subject with no waste named in the part is 'other' (_bare_water: "Water was still flowing to the
    stream")."""
    last, farm_seen = None, False
    for m in MOVER_WORD.finditer(before):
        farm_seen = farm_seen or bool(m.group("farm"))
        # clean water (a hose bib, a water line) after the waste leaves the waste the mover ("Manure from the barn and
        # water from the hose bib ran into Bear Creek")
        # and soil, sediment or mud after the waste is the waste's load ("manure and mud washed into the creek"); with no
        # waste named before it, it is another material ("CAUSES LARGE AMOUNTS OF SEDIMENT FROM THE FIELD TO ENTER AN
        # UNNAMED TRIBUTARY"), unless its part ties it to a barnyard, a feedlot, a lot or a pen ("Mud from the barnyard
        # ran into Bear Creek", "Silt entered Bear Creek from the feedlot"; never "Sediment from the construction pad")
        soil_of_lot = bool(m.group("soil")) and re.match(r"(?:mud|silt)$", m.group("soil"), re.I) and \
            bool(SOIL_OF_LOT.search(part if part is not None else before))
        last = "farm" if m.group("farm") or ((m.group("clean") or m.group("soil")) and farm_seen) or soil_of_lot \
            else "other"
    storm = [x for x in STORM_MOVER.finditer(before) if not re.search(r"\bwith\b[^.;,]{0,20}$", before[:x.start()], re.I)]
    if last is None and storm and not WASTE_NAMED.search(before) and not LOT_WORD.search(before):
        return "other"                  # never what the waste was mixed with ("some mixed with snow melt/stormwater")
    if last is None and part is not None and _bare_water(_subject(before), part):
        return "other"
    if last is None and water:
        subject = _subject(before)
        for m in WATER_MOVER.finditer(subject):
            if not (m.group("runoff") and RUNOFF_OF.search(subject[:m.start()])):
                return "other"
    return last or "farm"


def _subject(part: str) -> str:
    """The words of a clause before its first verb (CLAUSE_VERB or a release verb): its subject ("No manure" of "No
    manure entered the ditch", "Storm water" of "Storm water entered the intake"); the whole part when it has no
    verb."""
    m = re.search(rf"{CLAUSE_VERB.pattern}|\b{RELEASE}\b", part, re.I)
    return part[:m.start()] if m else part


def _place_subject(part: str, start: int) -> bool:
    """Whether the verb at start has a water or a conduit as its subject (it says where a place drains): "The
    tributary flows into ...", "a small creek that leads to ..."; never "Manure in the ditch flowed into ...", nor a
    pond of the waste system that overflows or discharges ("The holding pond overflowed into Bear Creek":
    STRUCTURE_RELEASE)."""
    before = part[:start]
    if STRUCTURE_RELEASE.match(part, start) and SYSTEM_POND_BEFORE.search(before):
        return False
    if PLACE_RELATIVE.search(before):
        return True
    if re.search(rf"\b(?:before|after|until|where|when|as)\s+(?:the\s+|a\s+)?(?:{WATER_NOUN}|{NAMED_WATER})\s+$", before,
                 re.I):
        return True                     # "The last crossing before the trib entered the Turkey River"
    course = PLACE_COURSE.search(before)
    if course and not MATERIAL_WORD.search(course.group(0)) and not RUNOFF_WASTE.search(course.group(0)):
        return True                     # "where a ditch crossing Example's property enters Water Hole Creek"
    opened = PLACE_OPEN.search(before)
    if opened and not MATERIAL_WORD.search(before) and \
            not re.search(r"\b(?:where|which|and|but)\b", before[opened.end():], re.I):
        return True
    return bool(PLACE_SUBJECT.search(before)) and not MATERIAL_WORD.search(before) and \
        not re.search(r"\b(?:in|on|from|with|of)\b", before, re.I)


def entries_in(part: str) -> list[dict]:
    """The waters the part says the waste went into, reached or is held in: {w, name, kind, hedged, farm}. Not a water
    after a negation, a distance word right before it, a finding after it that it was not seen there, or a verb whose
    subject is a water or a conduit. hedged when the part hedges (rule 3); farm False when another material is what
    entered (rule 4). "Mud Creek and Bear Creek": both."""
    out, hedged = [], _hedged(part)
    passive = (REACH_PASSIVE, REACH_PASSIVE_BARE)
    for rx in (REACH_INTO, REACH_VERB, REACH_SEEN, REACH_THEN, REACH_PASSIVE, REACH_PASSIVE_BARE):
        for m in rx.finditer(part):
            ws = m.start("w")
            if rx is REACH_THEN and (not re.search(rf"\b{RUNOFF_NOUN}{REACH_RELEASE}\b", part[:m.start()], re.I) or
                                     re.search(r"\b(?:which|that)\s+(?:then\s+)?(?:flows?|drains?|runs?|leads?|"
                                               r"empties|feeds|discharges)\b", part[:m.start()], re.I)):
                continue                                  # "then into" needs a release before it, never a place's course
            if rx is REACH_PASSIVE_BARE and REACH_PASSIVE.match(part, ws):
                continue                                  # the same words, read once with their verb
            if rx in passive and ws and re.match(r"[\w'’-]", part[ws - 1]):
                continue                                  # a word inside another word ("Millcreek")
            harm = rx is REACH_PASSIVE_BARE or (rx is REACH_PASSIVE and re.search(rf"{_HARM}$", m.group(0), re.I))
            if harm and not HARM_SUBJECT.match(part[:ws]):
                continue                                  # the water is not the clause's subject
            if rx in passive and (PURPOSE.search(part) or DRAIN_AFTER.search(part[m.end():])):
                continue                                  # a purpose, or a field label with its own answer ("Creek impacted: No")
            before = part[:ws] if rx not in passive else part[:m.end()]
            if NEGATION_W.search(before):
                continue
            if rx is REACH_SEEN and not (MATERIAL_WORD.search(before) or re.search(r"\bwaste\b", before, re.I)):
                continue
            followed = False
            if rx not in passive:
                if _place_subject(part, m.start()) or _actor_moves(part, m.start(), ws):
                    continue
                followed = bool(FOLLOWED.search(part[:m.start()]) and re.match(r"flow\b", m.group(0), re.I) and
                                not WASTE_NAMED.search(part[:ws]))   # a person following the flow (_water_reached)
                # "before entering" with no release before it says where a place goes ("Observable white material seen
                # in drainage ditch before entering creek"); after one it orders the waste's path ("The runoff flowed
                # across a vegetated area before entering the unnamed tributary")
                b = re.search(r"\b(?:before|prior\s+to)\s+(?:[\w'-]+\s+){0,3}?$", part[:m.start()], re.I)
                if b and not re.search(rf"\b{RUNOFF_NOUN}{REACH_RELEASE}\b", part[:b.start()], re.I):
                    continue
                if DISTANCE.search(re.sub(rf"{_ART}$", "", part[max(0, ws - 40):ws], flags=re.I)):
                    continue
                # a distance before the coordination the water ends ("into adjacent to a wetland and waterway")
                if rx is REACH_INTO and DISTANCE.search(part[max(0, m.end("prep") - 40):m.end("prep")]):
                    continue
            if NOT_SEEN.search(part[m.end("w"):]):
                continue
            if rx is REACH_INTO and re.match(r"discharg", m.group(0), re.I) and PERMIT_PART.search(PERMIT_BROKEN.sub(" ", part)):
                continue                                  # a permit's or a design's discharge
            if rx is REACH_INTO and RUNOFF_TO.match(m.group(0)) and \
                    (re.search(rf"{CLAUSE_VERB.pattern}|\b{RELEASE}\b", part[m.end("w"):], re.I) or
                     re.search(rf"{CLAUSE_VERB.pattern}|\b{RELEASE}\b", part[m.start() + RUNOFF_TO.match(m.group(0)).end():
                                                                          m.start("prep")], re.I) or
                     re.search(r"\bclean\s+(?:water\s+)?$", part[:m.start()], re.I)):
                continue                                  # a release noun with a verb in its phrase, or clean runoff
            runoff_noun = rx is REACH_INTO and bool(RUNOFF_TO.match(m.group(0))) and \
                re.match(r"run", m.group(0), re.I)
            if runoff_noun and not _runoff_of_waste(part, m.start()):
                continue                                  # runoff that no waste or production area is named with
            farm = _mover(before if rx not in passive else part, part=part) == "farm"
            said = hedged or (rx in passive and bool(HEARSAY.search(part))) or \
                bool(runoff_noun and RUNOFF_HABIT.search(part))
            if rx is not REACH_SEEN and rx not in passive:
                ahead = part[:m.start()]
                noun = bool(NOUN_BEFORE.search(ahead)) and re.match(r"(?:discharg|releas|spill)", m.group(0), re.I)
                said = said or bool(FUTURE_AUX.search(ahead)) or bool(noun and FUTURE.search(ahead))
            waters = [m.group("w")]
            # a name that goes on past the kind matched, to a kind in any case ("South Fork Bad RIver"), is the whole
            # name
            goes_on = NAME_GOES_ON.match(part, m.end("w"))
            if _named(m.group("w")) and NAME_OF_PLACE.match(part, m.end("w")):
                continue                                  # "to the Leon Creek Bridge": a place named for the water
            if rx is REACH_INTO:
                # a named water the coordination passes over is reached too ("runoff to Duck Creek and Coldwater
                # River", "into Mud Creek and Bear Creek")
                lead = part[m.end("prep"):ws]
                waters = [x.group("w") for x in LEAD_NAMED.finditer(lead)] + waters
            tail = part[m.end("w"):]
            while True:
                c = re.match(rf"(?:\s*,\s*(?:and\s+)?|\s+and\s+){_ART}(?P<w>{REACHED_WATER})", tail, re.I)
                if not c:
                    break
                waters.append(c.group("w"))
                tail = tail[c.end():]
            # an either-or that does not say a water was reached: "the discharge of manure wastewater to surface waters or
            # property not under your control" (an order's words, Water Code 13304)
            said = said or bool(EITHER_OR.match(tail)) or \
                (rx is not REACH_SEEN and rx not in passive and bool(EITHER_BEFORE.search(part[:ws]))) or \
                (rx is REACH_INTO and bool(GOING_TO.match(m.group(0))))
            for w in waters:
                name = _named(w)
                if not name and w == m.group("w") and re.search(r"\bthe\s+$", part[:ws], re.I):
                    # "the lake" after the lake's name in the same part is that lake ("the ditch continues to flow into
                    # Example Lake where there is evidence of manure floating in the lake")
                    same = [n for n in (_named(x.group(0)) for x in REACHED_NAMED_CASE.finditer(part[:ws]))
                            if n and _head(n) == _head(w)]
                    name = same[-1] if same else None
                if goes_on and w == m.group("w"):
                    name = (name + goes_on.group(0)) if name else None
                out.append({"w": name or w, "name": name, "kind": _head(w), "hedged": said, "farm": farm,
                            "harm": rx in passive, **({"followed": True} if followed else {})})
    seen, uniq = set(), []
    for e in out:
        key = (_norm(e["name"]) if e["name"] else None, e["kind"])
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    return uniq


def conduits_in(part: str) -> tuple[list[dict], list[dict]]:
    """Rule 5: ([conduit the waste entered: {kind, hedged, farm}], [conduit the record says leads to a named water:
    {kind, w, name, hedged}])."""
    hedged = _hedged(part)
    got, links = [], []
    for m in CONDUIT_ENTRY.finditer(part):
        before = part[:m.start("c")]
        if NEGATION_W.search(before) or _place_subject(part, m.start()):
            continue
        got.append({"kind": _conduit(m.group("c")), "hedged": hedged, "farm": _mover(before) == "farm"})
        # the conduits the same entry goes on into ("went into a roadside ditch and into a culvert that impacts ...")
        tail = part[m.end("c"):]
        while True:
            c = CONDUIT_ON.match(tail)
            if not c:
                break
            got.append({"kind": _conduit(c.group("c")), "hedged": hedged, "farm": _mover(before) == "farm"})
            tail = tail[c.end():]
    for m in CONDUIT_LINK.finditer(part):
        if NEGATION_W.search(part[m.start():m.start("w")]):
            continue
        links.append({"kind": _conduit(m.group("c")), "w": m.group("w"), "name": _named(m.group("w")),
                      "hedged": hedged})
    return got, links


def denials_in(part: str) -> list[dict]:
    """Rule 2: the waters the part plainly says were not reached or affected, or the waste was stopped short of or
    prevented from entering: {name, kind, general, other}. general for water in general ("No waterways were
    impacted"), other for "no other waters". None in a part that hedges, that tells what was or was not observed, or
    where the denial is what was meant to be done ("to contain manure before it reached the pond")."""
    if HEDGE.search(part) or OBSERVED.search(part) or FUTURE_DENIAL.search(part) or WHERE_WATER_IS.search(part):
        return []
    out = []
    for rx in STATED_NONE:
        for m in rx.finditer(part):
            if PURPOSE.search(part[:m.start("w")]):
                continue
            if m.start() and _place_subject(part, m.start()):
                continue                    # where a water goes ("The tributary passes through ... prior to reaching")
            w = m.group("w")
            name = _named(w)
            definite = re.search(r"\b(?:the|that|this)\s+(?:\w+\s+)?$", part[:m.start("w")], re.I)
            kind = _head(w)
            general = not name and (kind == "water" or not definite)
            out.append({"name": name, "kind": kind, "general": general,
                        "other": bool(re.search(r"\bother\b", m.group(0), re.I))})
    if not HEARSAY.search(part) and not PURPOSE.search(part):
        # the plain denial of a water said harmed, its water the clause's subject (HARM_NONE, HARM_SUBJECT)
        for m in HARM_NONE.finditer(part):
            ws = m.start("w")
            if (ws and re.match(r"[\w'’-]", part[ws - 1])) or not HARM_SUBJECT.match(part[:ws]):
                continue
            w = m.group("w")
            name, kind = _named(w), _head(w)
            definite = re.search(r"\b(?:the|that|this)\s+(?:\w+\s+)?$", part[:ws], re.I)
            out.append({"name": name, "kind": kind, "general": not name and (kind == "water" or not definite),
                        "other": False})
    if "?" in part or IMPACT_QUALIFIER.search(part):
        return out
    for rx in IMPACT_NONE:
        for m in rx.finditer(part):
            if IMPACT_NEGATED.search(part[:m.start()]) or PURPOSE.search(part[:m.start()]):
                continue
            w = m.group("w")
            name, kind = _named(w), _head(w)
            definite = re.search(r"\b(?:the|that|this)\s+(?:\w+\s+)?$", part[:m.start("w")], re.I)
            out.append({"name": name, "kind": kind, "general": not name and (kind == "water" or not definite),
                        "other": False, "impact": True})
    return out


# ---------------------------------------------------------------- texts in capitals
# The water rules find a named water by its capitals ("Bear Creek"). A text written all in capitals ("NO IMPACTS TO
# WATERWAYS AS EVERYTHING WAS CONTAINED ON THE ROAD", nearly every Wisconsin narrative, some Iowa statements) is read
# through a copy of the same length in which the letters are lower case and a water's name is capitalised: a kind of
# water (NAME_KIND, the shared NAMED_KIND: Creek, River, Lake, Pond, Branch, Run, Fork ...) and the one to four words
# before it, separated by any horizontal white space (a tab too), up to a word of NAME_STOP or another mark ("INTO
# WHITE CREEK (WBIC 1691700)" -> "into White Creek (wbic 1691700)", "TO THE CREEK" -> "to the creek", "ENTERED BEAR
# RUN" -> "entered Bear Run"). "UT" and "WOS" keep their capitals (an unnamed tributary, waters of the state). The
# rules' answer is then mapped back to the source's own words: every quoted sentence and every water name as the
# source wrote it (_restore, _restore_names). A text in mixed case is read as it is.
NAME_KIND = re.compile(rf"\b(?i:{NAMED_KIND})\b")
NAME_GAP = r"[^\S\r\n]+"
NAME_STOP = set("""a an the to into in onto on at of off from by with for near nearby and or nor but not no toward towards
that which where this these those it its their his her our them they he she we via through thru over under along across
within around behind beside past then than as is was were are be been being has have had did does do will would may might
could can should entered enter enters entering reached reach reaches reaching flowed flow flows flowing ran run runs
running went go goes going spilled spill spills spilling leaked leaking released discharged drained draining impacted
impacting affected washed carried carry carries traveled travelled made got manure waters water runoff unnamed un-named
unamed small large little-known local adjacent private farm same tributary tributaries trib side bank banks area edge
also eventually then directly confirmed unconfirmed unknown dried intermittent overflow retention detention sediment
settling storage holding fed waste wastewater lagoon surface prevent further stop more some any all""".split())
# words of a marsh's kind before it are no name in a text in capitals ("INTO A HAY MARSH")
MARSH_WORDS = {"hay", "cattail", "cattails", "sedge"}


def caps_text(text: str | None) -> bool:
    """Whether a text is written in capitals: at least 8 letters, 80 per cent or more of them upper case."""
    letters = [c for c in str(text or "") if c.isalpha()]
    return len(letters) >= 8 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def title_text(text: str | None) -> bool:
    """Whether a text is typed with (nearly) every word capitalised ("Example Af Base Is Discharging Into This Creek",
    entries of 2007 to 2010 in Georgia's complaint system): 5 words of letters or more, at least 85 per cent of them
    beginning with a capital, the small words too where it has any (TITLE_SMALL: "Is", "Into", "The"; three in four of
    them capitalised, so "Manure entered Bear Creek near the Example Farm Road Bridge" stays as written), and not a
    text in capitals (caps_text). Its capitals mark no name, so it is read through a reading copy as a text in capitals
    is."""
    words = re.findall(r"\b[A-Za-z][A-Za-z'’]*\b", str(text or ""))
    if len(words) < 5 or caps_text(text):
        return False
    if sum(w[0].isupper() for w in words) < 0.85 * len(words):
        return False
    small = [w for w in words if TITLE_SMALL.match(w)]
    return not small or sum(w[0].isupper() for w in small) >= 0.75 * len(small)


TITLE_SMALL = re.compile(r"^(?:a|an|the|of|to|in|into|on|at|and|or|from|by|for|with|is|was|were|are|that|this)$", re.I)
# a name after its kind word in a text typed with every word capitalised keeps its capitals in the reading copy ("Hog
# Waste Entered Lake Of The Ozarks Near The Farm")
KIND_FIRST = re.compile(r"\b(?:Lakes?|Reservoir)\s+(?:Of\s+The\s+)?(?!(?:Near|From|At|In|On|By|And|The|Of|To|Into|With)\b)"
                        r"[A-Z][\w'’-]*")


class ReadingCopy(str):
    """The reading copy of a text in capitals (normalise_caps), a string like any other that keeps the text it was
    copied from (source), so that clauses cuts it where that text is cut."""
    source: str


def normalise_caps(text: str | None) -> str:
    """The reading copy of a text in capitals (module comment above), the same length as the text, as a ReadingCopy
    that keeps the text; any other text (a reading copy too) as it is."""
    if isinstance(text, ReadingCopy):
        return text
    text = str(text or "")
    # a typographic apostrophe reads as a straight one ("He didn’t see any evidence that the material made it to any
    # storm drain" is a denial)
    plain = text.replace("’", "'").replace("‘", "'")
    if not (caps_text(text) or title_text(text)):
        if plain == text:
            return text
        copy = ReadingCopy(plain)
        copy.source = text
        return copy
    low = plain.lower()
    if len(low) != len(text):
        return text
    chars = list(low)
    for m in re.finditer(r"\b(?:UT|WOS)\b", text):
        chars[m.start():m.end()] = list(m.group(0))
    for m in NAME_KIND.finditer(low):
        if m.group(0).startswith("marsh") and re.search(rf"\b(?:{'|'.join(MARSH_WORDS)}){NAME_GAP}$", low[:m.start()]):
            continue
        words, pos = [], m.start()
        for _ in range(4):
            w = re.search(rf"([a-z][\w'’.-]*)({NAME_GAP})$", low[:pos])
            if not w or w.group(1).endswith("-") or w.group(1).rstrip(".'’") in NAME_STOP:
                break
            words.append(w.start(1))
            pos = w.start(1)
        if not words:
            continue
        for i in words + [m.start()]:
            chars[i] = chars[i].upper()
    if not caps_text(text):
        for m in KIND_FIRST.finditer(plain):
            chars[m.start():m.end()] = list(m.group(0))
    copy = ReadingCopy("".join(chars))
    copy.source = text
    return copy


def _restore(value: str | None, pairs: list[tuple[str, str]]) -> str | None:
    """value (a quote built from reading copies) in the source's own words: each copied sentence replaced by the
    sentence it was copied from."""
    if not value:
        return value
    for n, o in sorted(set(pairs), key=lambda x: -len(x[0])):
        if n != o and n:
            value = value.replace(n, o)
    return value


def _restore_names(names: str | None, texts: list[tuple[str, str]]) -> str | None:
    """'; '-joined water names found in reading copies, each as the source wrote it."""
    if not names:
        return names
    out = []
    for name in names.split("; "):
        rx = re.compile(r"\s+".join(re.escape(x) for x in name.split()))
        for n, o in texts:
            m = rx.search(n)
            if m:
                name = o[m.start():m.end()]
                break
        out.append(name)
    return "; ".join(dict.fromkeys(out))


def water_reached(materials: list[dict], texts: list[str]) -> dict:
    """{answer: yes | no | not stated, words, waterbody_text, hedged_words} by the fixed rules of the module docstring,
    from the material lines and the page's texts (the incident statement, then each staff note). A text in capitals is
    read through its reading copy (normalise_caps) and the answer quoted in the source's own words."""
    pairs = [(normalise_caps(t), str(t or "")) for t in texts]
    w = _water_reached(materials, [n for n, _ in pairs])
    if all(n == o for n, o in pairs):
        return w
    sentences = [(a, b) for n, o in pairs for a, b in zip(clauses(n), clauses(o))]
    out = dict(w)
    for k in ("words", "hedged_words"):
        if out.get(k):
            out[k] = _restore(out[k], sentences)
    out["waterbody_text"] = _restore_names(w.get("waterbody_text"), pairs)
    return out


# a part that opens on its verb, its subject in the part before it ("... a branch that originates on Mr. Example's
# property" and "enters Kickapoo Creek")
BARE_PREDICATE = re.compile(rf"^\W*(?:(?:then|also|eventually|subsequently|later)\s+)*(?:{CLAUSE_VERB.pattern}|"
                            rf"\b{RELEASE}\b)", re.I)
_DETERMINERS = {"the", "a", "an", "this", "that", "its", "their", "his", "her"}
# the part before each bare predicate of the texts the agency's own parts were taken from (water_reached_own reads its
# parts as sentences of their own: "enters Kickapoo Creek." keeps "... a branch that originates on ..." before it)
_LEADS: ContextVar[dict] = ContextVar("_LEADS", default={})


def _parts_before(texts: list[str]) -> dict:
    """{bare predicate: the part before it in its sentence} of texts in reading form."""
    out = {}
    for t in texts:
        for c in clauses(t):
            ps = parts(c)
            for k in range(1, len(ps)):
                if BARE_PREDICATE.match(ps[k]):
                    out.setdefault(ps[k].strip(), ps[k - 1])
    return out


def _lead_of(prev: str) -> str:
    """The subject a bare predicate carries over from the part before it: the noun that part's last relative clause is
    about ("a branch" of "... observed a branch that originates on Mr. Example's property"), else that part's own
    subject (_subject: "When open, the water from the open sluice gate" of "... flows to an unnamed ditch")."""
    rel = None
    for m in re.finditer(r"\b(?:that|which|who)\s+(?=\S)", prev, re.I):
        rel = m
    if rel and re.search(rf"{CLAUSE_VERB.pattern}|\b{RELEASE}\b|\b\w+(?:es|ed|s)\b", prev[rel.end():], re.I):
        words = prev[:rel.start()].split()[-4:]
        cut = max((i for i, w in enumerate(words) if w.lower() in _DETERMINERS), default=len(words) - 1)
        return " ".join(words[cut:])
    return _subject(prev)


def _water_reached(materials: list[dict], texts: list[str]) -> dict:
    """water_reached on texts already in reading form. A part that opens on its verb carries the subject of the part
    before it (_lead_of): a water's, a branch's or a conduit's own course is no entry (a conduit's to a named water is
    rule 5's link), and plain water's course is no release of waste (_bare_water)."""
    entries, denials, got, links = [], [], [], []
    for c, nxt, earlier in ((c, cs[i + 1] if i + 1 < len(cs) else None, " ".join(cs[:i]))
                            for cs in (clauses(t) for t in texts) for i, c in enumerate(cs)):
        # a question ends where its mark is: it denies nothing, and what follows it is read on its own ("No impacts to
        # waterways? Manure entered Bear Creek.")
        for q in re.split(r"(?<=\?)\s+", c):
            asked = q.rstrip().endswith("?")
            ps = parts(q)
            for k, p in enumerate(ps):
                # a water said harmed: never in a question, and withdrawn by what follows it in the sentence or the
                # next one ("..., but this was not confirmed"), as a drain entry is (DRAIN_QUALIFIED)
                after = ps[k + 1:] + ([(parts(nxt) or [""])[0]] if nxt else [])
                withdrawn = asked or any(DRAIN_QUALIFIED.search(x) for x in after)
                # a person who followed the flow found where it went only where the waste is named before in the text
                # ("Landowner discovered manure leaving north pits ... Followed the flow to his private pond"; never
                # "The investigators ... followed the flow down to the tributary in question" with no waste named)
                es = [e for e in entries_in(p) if not (e.get("harm") and withdrawn)]
                if any(e.get("followed") for e in es) and not (
                        RUNOFF_WASTE.search(earlier) or any(x.group("farm") for x in MOVER_WORD.finditer(earlier))):
                    es = [e for e in es if not e.get("followed")]
                g, lk = conduits_in(p)
                prev = (ps[k - 1] if k else _LEADS.get().get(p.strip())) if BARE_PREDICATE.match(p) else None
                lead = _lead_of(prev) if prev else None
                if lead is not None and es:
                    place = PLACE_LEAD.match(lead)
                    if place and not (MATERIAL_WORD.search(prev) or RUNOFF_WASTE.search(prev)):
                        # the place's own course ("a branch that originates on ... and enters Kickapoo Creek"); a
                        # conduit's course to a named water is rule 5's link
                        if re.fullmatch(CONDUIT, place.group("p"), re.I):
                            lk += [{"kind": _conduit(place.group("p")), "w": e["w"], "name": e["name"],
                                    "hedged": e["hedged"]} for e in es if e["name"]]
                        es = []
                    elif _bare_water(lead, f"{prev} {p}"):
                        es = [dict(e, farm=False) for e in es]   # plain water's course ("When open, the water from
                        #                                          the open sluice gate flows to ... and enters ...")
                entries += [dict(e, clause=c) for e in es]
                denials += [] if asked else [dict(d, clause=c) for d in denials_in(p)]
                got += [dict(x, clause=c) for x in g]
                links += [dict(x, clause=c) for x in lk]
    # rule 5: a conduit the waste entered that the record says leads to a named water is an entry to that water
    for g in got:
        for lk in links:
            if g["kind"] == lk["kind"]:
                said = g["clause"] if g["clause"] == lk["clause"] else f"{g['clause']}. {lk['clause']}"
                entries.append({"w": lk["w"], "name": lk["name"], "kind": _head(lk["w"]),
                                "hedged": g["hedged"] or lk["hedged"], "farm": g["farm"], "clause": said})
    if any(e["farm"] for e in entries):
        denials = [d for d in denials if not d.get("impact")]     # an entry wins over an impact denial (rule 2)
    medium = any(m.get("medium") == "Surface Water" for m in materials if m.get("farm"))
    general = [d for d in denials if d["general"] and not d["other"]]
    named = [d for d in denials if not d["general"] and not d["other"]]

    def denied(e):
        return any(_same((e["name"], e["kind"]), (d["name"], d["kind"])) for d in named)

    farm = [e for e in entries if e["farm"] and not e["hedged"]]
    kept = [e for e in farm if not denied(e)]                      # rule 8: the waters entered and not denied
    maybe = [e for e in entries if e["farm"] and e["hedged"] and not denied(e)]
    names = lambda es: "; ".join(distinct_names(e["name"] for e in es)) or None  # noqa: E731
    words = lambda xs: ". ".join(dict.fromkeys(xs))  # noqa: E731
    stopped = [d for d in denials if not d["general"] and STOPPED.search(d["clause"])]
    if medium and not kept and not farm and not maybe and stopped:
        return {"answer": "no", "words": words(d["clause"] for d in stopped), "waterbody_text": None}
    if (kept or medium) and not general:
        said = (["Medium: Surface Water"] if medium else []) + [e["clause"] for e in kept]
        return {"answer": "yes", "words": words(said), "waterbody_text": names(kept)}
    if kept or medium or farm:
        # an entry and a denial disagree (a plain "no water" beside an entry, or every water entered also denied):
        # not stated (rules 8 and the last); the waters named are those said reached and not denied by name (rule 9)
        said = (["Medium: Surface Water"] if medium else []) + [e["clause"] for e in farm + maybe] + \
            [d["clause"] for d in denials]
        return {"answer": "not stated", "words": None, "waterbody_text": names(kept + maybe),
                "hedged_words": words(said)}
    if entries:
        # a hedged entry, or another material's entry: never a no (rules 2, 3, 4)
        return {"answer": "not stated", "words": None, "waterbody_text": names(maybe),
                "hedged_words": words([e["clause"] for e in entries])}
    if denials:
        return {"answer": "no", "words": words(d["clause"] for d in denials), "waterbody_text": None}
    return {"answer": "not stated", "words": None, "waterbody_text": None}


def drain_entered(texts: list[str]) -> str | None:
    """The clauses of the page's texts (the incident statement, then each staff note) that say the waste entered a
    drain (DRAIN), quoted, or None: by the rule "Drain entered" of the module docstring. A part that opens with a bare
    predicate ("and then entered the intake") is read with the subject of the part before it, so its "no" and its
    mover hold for both. None when any clause plainly denies waste reaching or entering a drain (DRAIN_NONE): the
    denial wins over an entry elsewhere on the page."""
    said = []
    sentences = [c for t in texts for c in clauses(t)]
    for i, c in enumerate(sentences):
        subject, ps = "", parts(c)
        nxt = (parts(sentences[i + 1]) or [""])[0] if i + 1 < len(sentences) else ""
        for k, p in enumerate(ps):
            head = re.sub(r"^(?:then|also|eventually|subsequently|later)\s+", "", p, flags=re.I)
            verb = re.match(rf"\s*(?:{CLAUSE_VERB.pattern}|\b{RELEASE}\b)", head, re.I)
            q = f"{subject} {p}" if verb and subject else p        # the shared subject carried to a bare predicate
            if not verb:
                subject = _subject(p)
                aux = AUX_CHAIN.match(p[len(subject):])
                subject += aux.group(0) if aux else ""
            q = DRAIN_OUTLET.sub("outlet", q)                       # a tile's outlet is never a drain entered
            if not HEDGE.search(q) and not PURPOSE.search(q):
                for rx in DRAIN_NONE:
                    for m in rx.finditer(q):
                        if "x" not in rx.groupindex or DRAIN_WASTE.search(m.group("x")):
                            return None
            if HEDGE.search(q):
                continue
            if any(DRAIN_QUALIFIED.search(x) for x in ps[k + 1:] + [nxt]):
                continue                                            # withdrawn by what follows it
            for rx in (DRAIN_ENTRY, DRAIN_SEEN):
                for m in rx.finditer(q):
                    before = q[:m.start("c")]
                    if NEGATION_W.search(before) or PURPOSE.search(before) or _place_subject(q, m.start()):
                        continue
                    if rx is DRAIN_SEEN and not (MATERIAL_WORD.search(before) or re.search(r"\bwaste\b", before, re.I)):
                        continue
                    if DISTANCE.search(re.sub(rf"{_ART}$", "", before[-40:], flags=re.I)):
                        continue
                    if DRAIN_SUBJECT.search(q[m.end("c"):]) or DRAIN_AFTER.search(q[m.end("c"):]):
                        continue
                    if _mover(before, water=True) != "farm":
                        continue
                    said.append(c)
    return ". ".join(dict.fromkeys(said)) or None


# ---------------------------------------------------------------- whose words: the agency's, the party's, another's
# A complaint system's or an incident log's narrative mixes the agency's own words with the accounts it writes down:
# the complainant's, a caller's, a neighbour's, another agency's ("Contacted complainant; they indicated that the
# neighboring property is dumping pig waste ... and allowing it to run into a nearby creek"). A reader of such a source
# takes water reached from the agency's own parts only (water_reached_own) and decides record_kind by who speaks
# (who_speaks; for a spill log whose report comes from someone else, log_account). water_reached itself reads every
# word it is given.
#
# A part relays another's account (relayed_parts) when it holds a word of attribution (RELAYED: reportedly, according
# to, told, per the complainant, "Complainant:", photos from the neighbor, alleged ...) or a verb of speech whose subject
# is another person (SPEECH: said, stated, reported, indicated, explained ...; never the agency's own subject, "Staff
# reported manure entered Bear Creek", and never a thing, "Sample results indicated manure entered Bear Creek", "The
# trip report says ..."). The account carries to the later parts of its sentence until a part opens on the agency's
# own subject (OWN_SUBJECT: we, I, staff, the inspector, the division, the department, the agency's initials); a
# relaying sentence that opens a passage (it ends in a colon or says "the following") carries to the end of its
# paragraph (a blank line). A part that tells what a complaint was about relays too and carries to the later parts of
# its sentence until the agency's own subject or a verb of finding (CASE_CONTENT: "to investigate the complaint of a
# CAFO operation that had flooded from all of the recent rain and washed the hog feces off his property and in to the
# nearby creek"; "We investigated the complaint about manure in Bear Creek and observed manure entering Bear Creek"
# keeps its finding). A noun that only names the case ("the complaint", "the trip report") relays nothing. A sentence
# that tells a complaint's receipt and its account carries the account into the sentences after it in its paragraph
# until one in the agency's own voice (COMPLAINT_TOLD).

# the words for a third party, one list for every rule that reads them; an owner of a neighbouring, adjacent or
# downstream place is one ("The caller, a neighboring property owner, reported ...", "The owner of the adjacent farm
# reported ..."), so are a pond's, a home's or a house's owner ("The pond owner reported ...", "The homeowner reported
# ...")
THIRD_PARTY = (r"anonymous(?:ly)?(?:\s+(?:caller|call|person|complaint|report))?|complain(?:ant|ants|t|ts|s|ed|ing)|"
               r"complaintants?|(?:private\s+|concerned\s+)?citizens?|residents?|neighbou?rs?|"
               r"(?:neighbou?ring|adjacent|adjoining|downstream)\s+(?:property\s+|land\s*|home\s*)?owners?|fisherm[ae]n|"
               r"(?:pond|lake|home|house|residence)\s*-?\s*owners?|"
               r"owners?\s+of\s+(?:the\s+|an?\s+)?(?:adjacent|adjoining|neighbou?ring|nearby|downstream)\s+[\w-]+|"
               r"passer-?s?by|passers?-by|motorists?|witness(?:es|ed)?|tipsters?|informants?|"
               r"person\s+who\s+wished\s+to\s+remain\s+anonymous")
OTHER_ACCOUNT = re.compile(rf"\b(?:{THIRD_PARTY})\b", re.I)
# the people of THIRD_PARTY (a complaint named as the case is no person speaking: "During the complaint investigation,
# manure was observed flowing into ...")
THIRD_PERSON = re.compile(rf"\b(?:{THIRD_PARTY.replace('complain(?:ant|ants|t|ts|s|ed|ing)|', 'complainants?|')})\b",
                          re.I)
# an official who reports what they found on scene: a sheriff, a deputy, the police, a fire department, a road crew
OFFICIAL = (r"(?:county\s+)?(?:sheriff\S*|deput(?:y|ies)|police|(?:state\s+)?troopers?|state\s+patrol|"
            r"fire\s+(?:department|dept\.?|chief|crews?|personnel)|firefighters?|hazmat|(?-i:DOT)|(?:road|highway)\s+crews?|"
            r"secondary\s+roads|emergency\s+management|(?-i:EMA?))")
OWN_WORDS = (r"we|i|staff|inspectors?|investigators?|the\s+(?:inspectors?|investigators?|division|department|agency|"
             r"field\s+office)|field\s+office\s+staff|(?-i:DNR|DEQ|EPD|TCEQ|MDE|DEP|EGLE|MPCA|IEMA|IDEM|KDHE|DEC|DOH|"
             r"ADEQ|EPA|FO\s*\d)")
OWN_SUBJECT = re.compile(r"^\W*(?:(?:and|but|then|so)\s+)*(?:(?:then|later|also|upon\s+\w+|during\s+(?:the|my|our)\s+"
                         r"[\w-]+(?:\s+[\w-]+)?|at\s+the\s+(?:time|site|property|farm|facility|location|dairy)"
                         r"(?:\s+of\s+(?:the\s+)?[\w-]+)?),?\s+)?"
                         rf"(?:{OWN_WORDS})\b(?:\s+staff)?", re.I)
# words of attribution: the part is another's account whoever writes it
RELAYED = re.compile(r"\b(?:reportedly|allegedly|supposedly|purportedly|told|tells|claim(?:s|ed|ing)|"
                     rf"alleg(?:es|ed|ing)|according\s+to|{IF}|unless|in\s+case|"
                     r"per\s+(?:the\s+|an?\s+)?(?:anonymous\s+)?(?:complainant|caller|reporter|neighbou?r)|"
                     r"(?:from|by)\s+(?:the\s+|a\s+)?(?:complainant|caller|neighbou?r|resident|citizen|reporter)|"
                     r"(?:complainant|caller|neighbou?r|resident)(?:'s|’s)\s+(?:photos?|pictures?|videos?|images?)|"
                     r"(?:photos?|pictures?|videos?|images?|footage)\s+(?:that\s+)?(?:the\s+|a\s+)?(?:complainant|"
                     r"caller|neighbou?r|resident|citizen|reporter)s?\s+(?:sent|provided|took|taken|submitted|shared|"
                     r"e-?mailed|texted|forwarded)|"
                     r"(?:complaint|allegation|concern)s?\s+(?:which|that)\s+(?:dealt|deals|concerned|concerns|"
                     r"was\s+about|is\s+about|involved|involves|alleged|claimed))\b|"
                     r"\b(?:complainant|caller|complaint|neighbou?r|reporter)\s*:", re.I)
# a verb of speech: another's account only when another person speaks. "related to" a person who hears what follows
# is speech ("The neighbor related to staff that manure entered Bear Creek"); "related to" anything else names a
# subject or a cause ("a timeline of events related to uncontained lots", "violations related to the lagoon that
# overflowed")
_HEARER = (rf"(?:us|me|him|her|them|(?:(?:the|our|an?|this|its|their|his|her)\s+)?(?:(?-i:[A-Z]{{2,6}})\s+)?"
           rf"(?:staff\w*|investigators?|inspectors?|officers?|deput(?:y|ies)|personnel|employees?|representatives?|"
           rf"officials?|specialists?|department|agency|division|field\s+office)|(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+"
           rf"(?-i:[A-Z][\w'’-]+)|(?-i:DNR|DEQ|EPD|TCEQ|MDE|DEP|EGLE|MPCA|IEMA|IDEM|KDHE|DEC|DOH|ADEQ|EPA))")
SPEECH = re.compile(rf"\b(?:said|says|stated|{STATES}|stating|reported|reporting|"
                    r"(?<!trip\s)(?<!site\s)(?<!inspection\s)(?<!investigation\s)reports(?!\s*[.,;:]|$)|"
                    r"indicat(?:es|ed|ing)|explain(?:s|ed|ing)|described|complained|thinks?|texted|e-?mailed|"
                    r"mention(?:s|ed)|contend(?:s|ed)|assert(?:s|ed)|believes?|believed|feels?|spoke\s+of|"
                    rf"speaks\s+of|talked\s+(?:of|about)|related(?!\s+to\b)|"
                    rf"related(?=\s+to\s+{_HEARER}\s*,?\s+(?:that|how)\b)|advised|"
                    r"informed\s+(?:us|me|staff|epd|the\s+\w+)\s+that)\b",
                    re.I)
_AUX_WORDS = {"was", "were", "is", "are", "had", "has", "have", "been", "also", "then", "later", "further", "had",
              "who", "that", "and", "later", "again", "verbally", "initially", "originally", "first"}
THING_WORDS = re.compile(r"^(?:samples?|sampling|results?|tests?|testing|reports?|data|records?|photos?|pictures?|"
                         r"readings?|analysis|analyses|screening|monitoring|investigations?|inspections?|maps?|"
                         r"topography|strips?|observations?|findings?|letters?|memo)$", re.I)
OWN_WORD = re.compile(rf"^(?:{OWN_WORDS})$", re.I)
CASE_CONTENT = re.compile(r"\b(?:complaints?|allegations?|concerns?|reports?)\s+(?:of|about|regarding|concerning)\b|"
                          r"\b(?:complaints?|allegations?)\b[^.;:]{0,80}?\b(?:regarding|concerning)\b", re.I)


def _speaker_word(before: str) -> str:
    """The word that speaks: the last word before a verb of speech, the auxiliaries passed over."""
    words = re.findall(r"[\w'’.-]+", before)
    while words and words[-1].lower() in _AUX_WORDS:
        words.pop()
    return words[-1].strip(".") if words else ""


# A verb of finding whose subject is a person who is not the agency's staff is that person's account, and relays it
# as a verb of speech would (non_staff_finding): a title and a name ("Mr. Example observed a hose running from the
# dairy farm to the creek"), a caller ("The caller I spoke with observed ..."), or a third person ("The neighbor
# observed ..."), at the part's head or after its last "that" ("DEQ staff reported that the caller observed ..."), or
# named after "by" in a passive finding ("Manure was observed flowing into Bear Creek by the neighbor"). A span that
# names the agency is its staff ("Ms. Example of DEQ observed ...", "Dr. Example, the DEQ inspector, observed ..."). A
# person who only reports ("Mr. Example reported ...") is no finder.
NON_STAFF = (rf"(?:(?:the|a|an|one|another)\s+)?(?:[\w-]+\s+)?(?:callers?\b|{THIRD_PERSON.pattern})|"
             r"(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+(?-i:[A-Z])[\w'’-]*")
NON_STAFF_HEAD = re.compile(r"^\W*(?:[\d:/]+\s*(?:hrs?|[AP]\.?M\.?)?\s*[-:,]?\s*)?"
                            rf"(?:(?:and|but|then|so|later|also),?\s+)*(?P<who>{NON_STAFF})", re.I)
NON_STAFF_BY = re.compile(rf"\b(?:was|were|been|is|are)\s+(?P<v>{FINDING_VERB.pattern})[^.;]{{0,80}}?\bby\s+"
                          rf"(?P<who>{NON_STAFF})", re.I)
# the surnames of the agency's staff its texts name (staff_names), while a row is read
_KNOWN_STAFF: ContextVar[frozenset] = ContextVar("_KNOWN_STAFF", default=frozenset())
SUBJECT_CUT = re.compile(r"\b(?:that|where|when|while|and|because)\b(?=\s+(?:we|i|he|she|they|staff|the|a|an|"
                         r"(?-i:[A-Z])))", re.I)
OWN_HEAD = re.compile(rf"^\W*(?:{OWN_WORDS})\b", re.I)
# the agency named in a person's span: its initials (OWN_WORDS) or its own words for itself
STAFF_NAMED = re.compile(r"\b(?:(?-i:" + OWN_WORDS.split("(?-i:")[1].rstrip(")") + r")|Mo\s*DNR|department|division|"
                         r"agency|field\s+office)\b", re.I)


def non_staff_finding(part: str) -> str | None:
    """The words of a part in which a person who is not the agency's staff saw or found the waste or a release (the
    comment above: "Mr. Example observed"), or None."""
    m = FINDING_VERB.search(part)
    if not m or not (WASTE_NAMED.search(part) or RELEASE_NAMED.search(part)):
        return None
    head = part[:m.start()]
    # the verb's own subject: the words after the last "that", "where", "when" or "and" that opens a clause of its own
    # ("Mr. Example escorted us to the field where we documented ..." is the agency's finding)
    cuts = list(SUBJECT_CUT.finditer(head))
    h = head[cuts[-1].end():] if cuts else head
    if not NON_STAFF_HEAD.match(h) and OWN_HEAD.match(h):
        return None
    s = NON_STAFF_HEAD.match(h)
    known = _KNOWN_STAFF.get()
    if s and not STAFF_NAMED.search(h) and not any(re.search(rf"\b{re.escape(n)}\b", s.group("who")) for n in known):
        return f"{h[s.start('who'):].strip()} {m.group(0)}"
    b = NON_STAFF_BY.search(part)
    return part[b.start("v"):b.end()] if b and not STAFF_NAMED.search(b.group("who")) else None


def relays(x: str) -> bool:
    """Whether a part relays another's account (the comment above), a non-staff person's finding included."""
    if RELAYED.search(x) or non_staff_finding(x):
        return True
    for m in SPEECH.finditer(x):
        who = _speaker_word(x[:m.start()])
        if OWN_SUBJECT.search(x) or OWN_WORD.match(who) or THING_WORDS.match(who):
            continue
        if not who:
            continue                    # "Reported to the field office ..." names no speaker
        return True
    return False


# a sentence that opens on speaking with another person opens a passage of that person's account, to the paragraph's
# end or a part on the agency's own subject ("Spoke With Ms. Example. ... This Hasnot Been Done And Manure Is Washing
# Into Her Pond")
SPOKE_WITH = re.compile(r"^\W*(?:i\s+|we\s+)?(?:spoke|talked|speaking|talking)\s+(?:with|to)\b", re.I)


def relayed_parts(text: str | None) -> list[tuple[str, bool]]:
    """[(part, relayed)] of a text by the sentence and part cutters (clauses, parts), by the rule in the comment
    above. A passage a relaying sentence opens with a colon or "the following" runs to the paragraph's end; one that a
    sentence of speaking with another person opens (SPOKE_WITH) runs until a part on the agency's own subject."""
    token = _KNOWN_STAFF.set(_KNOWN_STAFF.get() | frozenset(staff_names([str(text or "")])))
    try:
        return _relayed_parts(text)
    finally:
        _KNOWN_STAFF.reset(token)


# a person who is not the agency's staff and found something in one sentence is the "he", "she" or "they" who finds in
# the next ("Mr. Example observed manure in the ditch. He noted manure entering Bear Creek." is Mr. Example's account)
PRONOUN_FINDER = re.compile(rf"^\W*(?:(?:and|then|later|also),?\s+)*(?:he|she|they)\b(?:\s+[\w-]+){{0,2}}?\s+"
                            rf"{FINDING_VERB.pattern}", re.I)


# a sentence that tells a complaint's receipt and its account (it relays, or tells what the complaint was about) opens
# that account, which runs into the sentences after it in its paragraph until one in the agency's own voice: its own
# subject, a verb of finding, a visit or a finding in the passive, as a spill log's opening account does (log_account)
# ("The complaint was received at approximately 11:00 stating the facility had run their reel gun all day and night.
# Tailwater was leaving the property, entering the complainant's yard, crossing the road and going into a lake. The
# investigation found ..."; the second sentence is the complaint's). A complainant's statement relays its own sentence
# only ("The complainant stated manure entered the creek. Manure entered Bear Creek below the pasture." keeps the
# second), and so does the staff's telling of a complaint ("Cahill explained a complaint was filed about his pig pen")
_TOLD_CONTENT = r"(?:stating|states|alleging|alleges|claiming|reporting|regarding|concerning|about|that|indicating)"
COMPLAINT_TOLD = re.compile(rf"\b(?:complaints?|allegations?|tips?)\s+(?:was|were|had\s+been|has\s+been)\s+(?:\w+\s+)?"
                            rf"(?:received|taken|filed|made|phoned|called|lodged|submitted|logged)\b[^.;]{{0,80}}?"
                            rf"\b{_TOLD_CONTENT}\b|"
                            rf"\breceived\s+(?:an?\s+|the\s+)?(?:\w+\s+)?(?:complaint|allegation|tip)s?\s+"
                            rf"(?:\w+\s+){{0,6}}?(?:{_TOLD_CONTENT}|of)\b", re.I)


def _complaint_told(x: str) -> bool:
    """Whether a part tells a complaint's receipt with its account (COMPLAINT_TOLD), never as another's speech."""
    m = COMPLAINT_TOLD.search(x)
    return bool(m) and not SPEECH.search(x[:m.start()])


def _own_voice(x: str) -> bool:
    """Whether a part is in the agency's own voice: its own subject, a verb of finding or a visit."""
    return bool(OWN_SUBJECT.search(x) or FINDING_VERB.search(x) or VISIT.search(x) or PASSIVE_FINDING.search(x))


def _relayed_parts(text: str | None) -> list[tuple[str, bool]]:
    out = []
    for para in re.split(r"\n\s*\n", str(text or "")):
        passage, finder, told = None, False, False
        for c in clauses(para):
            ps = parts(c)
            if told and passage is None and not any(_own_voice(x) for x in ps):
                out += [(x, True) for x in ps]          # the complaint's account goes on (COMPLAINT_TOLD)
                finder = False
                continue
            told = False
            carried, case, opens = passage is not None, False, None
            before, finder = finder, False
            for x in ps:
                if non_staff_finding(x) or (before and PRONOUN_FINDER.match(x)):
                    finder = True
                elif OWN_SUBJECT.search(x):
                    finder = before = False
                if (before and PRONOUN_FINDER.match(x)) or relays(x) or SPOKE_WITH.match(x):
                    carried = True
                    if c.rstrip().endswith(":") or re.search(r"\bthe\s+following\b", x, re.I):
                        opens = "colon"
                    elif SPOKE_WITH.match(x) and opens is None:
                        opens = "spoke"
                elif CASE_CONTENT.search(x):
                    case = True
                elif case and (OWN_SUBJECT.search(x) or FINDING_VERB.match(x.strip())):
                    case = False
                elif carried and passage != "colon" and OWN_SUBJECT.search(x):
                    carried = False
                    passage = None
                out.append((x, carried or case))
            # the sentence ends in the complaint's account
            told = bool((carried or case) and any(r and _complaint_told(x) for x, r in out[-len(ps):]))
            passage = opens or passage
    return out


def own_texts(texts: list[str]) -> list[str]:
    """The texts with every relayed part taken out (relayed_parts); each kept part is read as a sentence of its own
    ("The complainant reported manure entering Mud Creek and we observed manure entering Bear Creek" keeps "we
    observed manure entering Bear Creek")."""
    out = []
    for t in texts:
        kept = [x for x, r in relayed_parts(t) if not r]
        if kept:
            out.append(" ".join(c if re.search(r"[.;?!:]$", c) else c + "." for c in kept))
    return out


def _staff_known(texts: list[str], agency: tuple[str, ...] = ()):
    """Set the agency's named staff (staff_names) of a row's texts for the reading of that row; returns the token."""
    return _KNOWN_STAFF.set(_KNOWN_STAFF.get() | frozenset(staff_names([str(t or "") for t in texts], agency)))


def water_reached_own(materials: list[dict], texts: list[str]) -> dict:
    """water_reached on the agency's own parts only (relayed_parts): its yes, its no and the waters it names come from
    them. Where the whole text gives a yes the agency's own parts do not, relayed is True and the relayed words are
    kept in hedged_words (raw), never as a named water or a denial."""
    token = _staff_known(texts)
    try:
        return _water_reached_own(materials, texts)
    finally:
        _KNOWN_STAFF.reset(token)


def _water_reached_own(materials: list[dict], texts: list[str]) -> dict:
    w = water_reached(materials, texts)
    if not any(r for t in texts for _, r in relayed_parts(t)):
        return w
    token = _LEADS.set(_parts_before([normalise_caps(t) for t in texts]))
    try:
        own = water_reached(materials, own_texts(texts))
    finally:
        _LEADS.reset(token)
    if own["answer"] == "yes" or w["answer"] != "yes":
        return own
    said = [x for x in (w.get("words"), own.get("hedged_words")) if x]
    return {**own, "hedged_words": ". ".join(dict.fromkeys(said)) or None, "relayed": True}


# Who speaks in a source's row (who_speaks), four cases:
#   "agency": the agency's own staff saw, measured or confirmed the release (staff_finding: a part whose subject is
#     the agency or its staff, by its words for itself, its initials or a named member of it, "Ms. Example of DEQ",
#     "Dr. Example, the DEQ inspector,", with a verb of finding and a release named, no negation, no hedge, no third
#     party and no attribution in the part, and the finding its own, never a caller's or another person's it tells
#     (non_staff_finding: "DEQ staff reported that the caller observed ..."); a bare verb after such a subject in the
#     same sentence keeps it: "Investigators responded to a complaint and noted manure entering Bear Creek"; a preamble
#     of time or place may come first, "Upon arrival in the area (17:30) the investigator observed ..."; staff the
#     texts name, "Environmental Investigator, Sam Example", "Sam Example, TCEQ investigator,", "investigated by Sam
#     Example", are staff by their surname afterwards, "Mr. Example observed ..."; the agency's inquiry finds too, "The
#     investigation found tailwater run-off leaving the LMU"; never a finding of a relative clause, "... where
#     discharges were documented in the past"; never clean water, roof runoff or plain water, "The investigators
#     determined this pipe was runoff from the roofed area of the freestall barns"; never the farm's own application
#     with no release beyond it, "observed wastewater flowing from a pivot in LMU 1A"; a complainant's place in the
#     possessive is a place, "running into the yard beside the complainant's house"), or a finding in the passive in the
#     agency's own texts of a release beyond the farm's own application ("A discharge was observed and sampled", or the
#     waste or a flow from the waste system found on its way beyond the farm, "Wastewater was observed standing in pools
#     ... in a trail leading onto a neighbor's property"; never "The wastewater was noted to be flowing south and west
#     from the point of application", "a water discharge was observed", "Clean water flow from the roof gutters into
#     the ditch was observed") that no denial of a discharge in those texts cancels ("No
#     conclusive evidence of a discharge was found": passive_finding), or the agency's own parts give a yes;
#   "party": the party responsible reports its own release (party_report): the party the subject of an active verb of
#     reporting (PARTY_REPORT: "The responsible party called to report a spill", "The operator called to report the
#     spill at the dairy", "The facility self-reported the overflow"; never "The responsible party was contacted"), or
#     the operation or one of its people (FARM_REPORT: "Example Dairy reported ...", "... is an employee of the pig
#     farm and was instructed to make an OERS report"), a release or the waste named in its sentence or the report
#     itself made (never "The operator reported that the tear was to be repaired"); never an owner of another's place
#     (OTHER_OWNER: "The caller, a neighboring property owner, reported ...", a pond's or a home's owner, the owner of
#     the adjacent farm, a treatment plant's operator), never an owner or operator whose sentence names another
#     operation as the source (OTHER_SOURCE: "Property owner called about manure runoff from the farm next door into
#     her pond", a third person's account), never a report another person tells ("The neighbor stated that the
#     operator called to report ...", "The operator reported a release ..., the neighbor said") or that follows a
#     caller or another third person named before it in its sentence, never a report denied; or a person the row names
#     as the party who saw or found a release (party_finding: "owned and operated by Mr. Jack Example ... Mr. Example
#     observed wastewater discharging into Bear Creek");
#   "official": an official who is not the agency's staff, as the subject of a report or a finding of the release
#     (official_report: a sheriff, a deputy, the police, a fire department, a road crew, a state's DOT, "ODOT reported
#     manure spilled into Bear Creek"; another agency's staff, "ODA staff observed ...", "TPWD observed dead fish and a
#     discharge ..."; a named person of another agency, "Sam Example of BES found manure in the ditch"; a city or county
#     official): the agency's record of a reported spill; never an official who is only on scene, responds, arrives or
#     visits ("POLICE AND FIRE WERE ONSCENE" beside a caller's account, "The Example Fire Department arrived ... after
#     the fire was first observed"), who tells another's account ("The sheriff reported that a citizen saw ..."), who
#     only reports, calls or notifies where a citizen's, a motorist's or a caller's call is in the row ("ODOT reported
#     manure spilled into Bear Creek. A motorist called it in.": that person's account, called_in), denies, hedges or
#     is still on the way; OFFICIAL_CASE turns this case off;
#   "other": anyone else's account (third_party: a complaint, a complainant, a private citizen, a neighbour, an
#     anonymous caller, a witness, a neighbouring property owner; a third-party word the text denies, "No complaints
#     were received", or one that names a person only as the owner of the place the waste went to, "drains off on to
#     the neighbor's property", "near the neighbor's house", is none), or a non-staff person's finding
#     (non_staff_finding: "Mr. Example observed a hose running from the dairy farm to the creek", and the "he", "she"
#     or "they" who finds in the next sentence, PRONOUN_FINDER): a complaint, "complaint, not confirmed";
#   None: the row does not say who speaks; the reader keeps its own rule.
# The staff's own finding wins over the others; the party's own report and an official's win over another's account.
STAFF_SUBJECT = rf"(?:{OWN_WORDS})"
# the agency's own nouns for its staff, without the pronouns: "I" and "we" are the staff only at the part's head ("The
# caller I spoke with observed ..." is the caller)
STAFF_NOUN = OWN_WORDS.replace("we|i|", "", 1)
STAFF_INITIALS = OWN_WORDS.split("(?-i:")[1].rstrip(")")
_PERSON = r"(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?(?-i:[A-Z][\w'’-]+)(?:\s+(?-i:[A-Z][\w'’-]+)){0,2}"
RELEASE_NAMED = re.compile(r"\b(?:discharg\w*|releas\w*|spill\w*|overflow\w*|overtop\w*|leak\w*|run-?off|wash-?outs?|"
                           r"flowing|entering|draining|running)\b", re.I)
# a release named in a finding: never a line, a hose, a pipe, a road, a fence or a water that runs or flows ("The
# investigator noted a line running across the road")
FIXTURE_RUNS = re.compile(r"\b(?:lines?|hoses?|pipes?|pipelines?|roads?|fences?|ditch(?:es)?|creeks?|streams?|rivers?)\s+$",
                          re.I)


# a release of clean water is no release of waste: roof runoff and clean runoff with no waste named in the part ("The
# investigators determined this pipe was runoff from the roofed area of the freestall barns"; never "roof runoff mixed
# with manure"), and plain water's release with no waste, lot, animal, operation or word of colour, smell or
# contamination named in the part ("a water discharge was observed from the storm drainage ditch at the sluice gates",
# "Water was observed flowing into the creek", "clean water running from the roof gutters"; never "a stormwater
# discharge from the pens")
ROOF_RUNOFF = re.compile(r"\b(?:roof(?:ed)?|clean)\s+(?:[\w-]+\s+){0,2}?(?:run-?offs?|water)\b|"
                         r"\brun-?offs?\s+(?:from|off)\s+(?:the\s+|a\s+)?(?:[\w-]+\s+){0,3}?roof\w*", re.I)
CLEAN_GOES_ON = re.compile(r"(?:\s+(?:was|were|is|are|been|being|observed|seen|noted|found|\w+ly))*\s+"
                           r"(?:flowing|running|draining|entering|discharging)\b", re.I)
WATER_RELEASE = re.compile(r"\b(?:(?:storm|rain|fresh|clean|clear|well)\s*-?\s*)?waters?\s+(?:(?:was|were|is|are)\s+)?"
                           r"(?:discharg\w*|releas\w*|spill\w*|leak\w*|run-?offs?|flow\w*|running|draining|"
                           r"entering)\b", re.I)


def _clean_spans(x: str) -> list[tuple[int, int]]:
    """The spans of a part that name clean water's runoff or release (ROOF_RUNOFF with no waste named, with its own
    flow after it, CLEAN_GOES_ON: "Roof runoff was observed flowing into the ditch"; WATER_RELEASE of plain water)."""
    clean = []
    for m in [] if RUNOFF_WASTE.search(x) else ROOF_RUNOFF.finditer(x):
        on = CLEAN_GOES_ON.match(x, m.end())
        clean.append((m.start(), on.end() if on else m.end()))
    if _bare_water("water", x):
        clean += [m.span() for m in WATER_RELEASE.finditer(x)]
    return clean


def release_named(x: str) -> bool:
    """Whether a part names a release (RELEASE_NAMED), never what a fixture or a water does (FIXTURE_RUNS), nor a
    release of clean water (ROOF_RUNOFF, WATER_RELEASE, _bare_water)."""
    if _bare_water(_subject(x), x):
        return False
    clean = _clean_spans(x)
    return any(not FIXTURE_RUNS.search(x[:m.start()]) and not any(a <= m.start() < b for a, b in clean)
               for m in RELEASE_NAMED.finditer(x))


PARTY_REPORT = re.compile(r"\bself[-\s]?report\w*|\b(?:the\s+)?(?:responsible\s+party|(?-i:RP)|owner|operator|"
                          r"permittee|hauler|applicator|contractor|facility|company|(?:farm\s+|site\s+)?manager)"
                          r"\s*,?\s+(?:of\s+the\s+(?:farm|dairy|facility|operation)\s+|of\s+(?:the\s+)?(?:[\w'’&.-]+\s+){0,4}?"
                          r"(?:farms?|dair(?:y|ies)|facilit(?:y|ies)|operations?|feed\s*lots?|ranch(?:es)?)\s*,\s+)?"
                          r"(?:itself\s+)?"
                          r"(?:called|reported|notified|contacted)\b(?!\s+by\b)", re.I)
# the operation (a farm, a dairy, a ranch, a feedlot ...) or one of its people (an employee, the owner, the manager ...)
# as the one who reports
OPERATION_NOUN = r"(?:farms?|dair(?:y|ies)|ranch(?:es)?|feed\s*lots?|CAFOs?|digesters?|facilit(?:y|ies)|operations?)"
FARM_ROLE = (r"(?:employees?|workers?|owners?|operators?|managers?|fore(?:man|men)|herds(?:man|men)|staff|personnel|"
             r"representatives?)")
REPORTS = r"(?:report(?:ed|ing|s)?|self[-\s]?report\w*|called|calling|notified|contacted)"
FARM_REPORT = re.compile(
    rf"\b{FARM_ROLE}\s+(?:of|at|for|with)\s+(?:the|a|an|this|that|their|his|her)\s+(?:[\w'’-]+\s+){{0,2}}?"
    rf"{OPERATION_NOUN}\b[^.;]{{0,80}}?\b{REPORTS}\b|"
    rf"\b(?:the|a|an)\s+(?:[\w'’-]+\s+){{0,2}}?{OPERATION_NOUN}(?:'s|’s)\s+(?:[\w-]+\s+)?{FARM_ROLE}\b"
    rf"[^.;]{{0,80}}?\b{REPORTS}\b|"
    rf"^\W*(?:(?:the|a|an)\s+)?(?:[\w'’&-]+\s+){{0,3}}?{OPERATION_NOUN}\s+(?:(?:has|had|have|also|then|later)\s+)*"
    rf"{REPORTS}\b", re.I)
# an owner of another's place, within the words before the report: a neighbouring, adjacent, nearby, downstream or
# upstream owner, a pond's, a lake's or a home's (the third-party words), or the operator of a plant that is no farm
# ("The treatment plant operator called to report manure in the creek": no party; the plant's operator, who may be the
# one who called it in for the agency to find, is no third-party word)
OTHER_OPERATOR = (r"(?:(?:waste)?water\s+|sewage\s+|sewer\s+|treatment\s+|ethanol\s+|power\s+|processing\s+)+"
                  r"(?:plant\s+)?(?:operators?|owners?|managers?|superintendents?)|plant\s+(?:operators?|managers?)")
OTHER_OWNER = re.compile(rf"\b(?:neighbou?r\w*|adjacent|nearby|downstream|upstream|{THIRD_PARTY}|{OTHER_OPERATOR})\b",
                         re.I)
# another operation named as the source of what is reported: "manure runoff from the farm next door", "manure from the
# dairy across the road", "from the neighboring hog farm"; the owner or operator who reports it is no party
_OTHER_OP = rf"(?:{OPERATION_NOUN}|confinements?|(?:hog\s+|cattle\s+|dairy\s+|turkey\s+|poultry\s+)?barns?|lots?|sites?)"
OTHER_SOURCE = re.compile(
    rf"\bfrom\s+(?:the|a|an|that|this)\s+(?:[\w'’-]+\s+){{0,2}}?{_OTHER_OP}\s+(?:next\s+door|across\s+(?:the\s+)?"
    rf"(?:road|street|highway|way|field|creek|ditch|fence)|nearby|down\s+the\s+(?:road|street|hill)|up\s+the\s+"
    rf"(?:road|street|hill)|(?:to\s+the\s+)?(?:north|south|east|west)(?:east|west)?(?:\s+of\b)?|upstream|upgradient)\b|"
    rf"\bfrom\s+(?:the|a|an)\s+(?:neighbou?ring|adjacent|adjoining|nearby|neighbou?r['’]?s|other|another|upstream)\s+"
    rf"(?:[\w'’-]+\s+){{0,2}}?{_OTHER_OP}\b", re.I)
REPORT_DENIED = re.compile(rf"\b(?:not|never|{_NO}|failed|refused|unable)\b|n['’]t", re.I)
# a person who speaks: a caller or a third person (a verb of speech whose subject is one tells that person's account)
SPEAKER_WORD = re.compile(rf"^(?:callers?|reporters?|{THIRD_PERSON.pattern})$", re.I)


def _negated_before(before: str) -> bool:
    """Whether a negation earlier in a part reaches the word after before: none of a comma, a semicolon or "but"
    stands between ("There have not been any complaints from the nearby residents"; "There have been no complaints
    but the neighbor says ..." keeps "neighbor")."""
    m = None
    for m in re.finditer(rf"\b(?:{_NO}|not|never|nor|none|without)\b|n['’]t", before, re.I):
        pass
    return bool(m) and not re.search(r"[,;]|\bbut\b", before[m.end():], re.I)


# a third-party word that names a person only as the owner of a place: the place the waste ran to ("drains off on to
# the neighbor's property") or any place in the possessive ("near the neighbor's house", "past a resident's home"); a
# farm, a barn or a lot is the operation's, never such a place ("Manure from the neighbor's farm" is a neighbour's
# word); a word that names a person by the report itself (a complainant, an anonymous caller, a witness) is never a
# place's owner
POSSESSIVE = re.compile(r"^(?:'s|’s|'|’)\s")
REPORTER_WORD = re.compile(r"(?:complain|anonymous|witness|tipster|informant|person\s+who)", re.I)
TO_PLACE_BEFORE = re.compile(r"\b(?:on\s*to|into|in\s+to|to|toward|towards|across|over|under|through|entered|entering|"
                             r"enters|reached|reaching|reaches|flooded|flooding|floods|impacted|impacting|impacts|"
                             r"affected|affecting|affects)\s+(?:(?:the|a|an|his|her|their|its|one|two|several|"
                             r"adjoining|adjacent|nearby)\s+)?(?:[\w-]+\s+)?$", re.I)
PLACE_AFTER = re.compile(r"^(?:'s|’s|'|’)?\s+(?:[\w-]+\s+)?(?:propert(?:y|ies)|lands?|yards?|fields?|pastures?|"
                         r"parcels?|acreage|homes?|houses?|driveways?|wells?|ponds?|ditch(?:es)?|"
                         r"fence(?:\s*lines?)?|gardens?|lawns?|grounds?)\b", re.I)


# the release the reporter names as the reporter's operation's own: "its lagoon overflowed", "his own pit"
OWN_RELEASE = re.compile(r"\b(?:its|his|her|their)\s+own\b|\b(?:its|his|her|their)\s+(?:[\w-]+\s+)?(?:lagoons?|pits?|"
                         r"tanks?|basins?|storage|structures?|spreaders?|tankers?|pumps?|hoses?|pipes?)\b", re.I)


def third_party(text: str | None, owner_places: bool = False) -> str | None:
    """The first third-party word (OTHER_ACCOUNT) of a text that is a person speaking, or None: not one a negation
    earlier in its own part reaches ("No complaints were received"), nor one that names a person only as the owner of
    a place (the comment above). An owner or an operator who reports what another operation released (OTHER_SOURCE in
    the sentence: "Property owner called about manure runoff from the farm next door into her pond") is a third person
    too: the words of the report. owner_places: a word that names the person by the report is a place's owner too when
    it owns the place in the possessive ("running into the yard beside the complainant's house", in the agency's own
    finding)."""
    for c in clauses(str(text or "")):
        for p in parts(c) or [c]:
            for m in OTHER_ACCOUNT.finditer(p):
                if _negated_before(p[:m.start()]):
                    continue
                after = p[m.end():]
                if PLACE_AFTER.match(after) and (not REPORTER_WORD.match(m.group(0)) or
                                                 (owner_places and POSSESSIVE.match(after))) and \
                        (POSSESSIVE.match(after) or TO_PLACE_BEFORE.search(p[:m.start()])):
                    continue
                if re.match(r"owners?\s+of\b", m.group(0), re.I) and OWN_RELEASE.search(c[c.find(p) + m.end():]):
                    continue            # the owner of the neighbouring dairy who reports its own lagoon's overflow
                return m.group(0)
        if OTHER_SOURCE.search(c):
            for rx in (PARTY_REPORT, FARM_REPORT):
                m = rx.search(c)
                if m and not REPORT_DENIED.search(m.group(0)) and m.start() < OTHER_SOURCE.search(c).start():
                    return m.group(0).strip()
    return None


def _told_by_other(span: str) -> bool:
    """Whether a span tells another person's account: a word of attribution, or a verb of speech whose speaker is a
    caller or a third person ("..., the neighbor said")."""
    if RELAYED.search(span):
        return True
    return any(SPEAKER_WORD.match(_speaker_word(span[:m.start()])) for m in SPEECH.finditer(span))


def party_report(texts: list[str]) -> str | None:
    """The words in which the party responsible reports its own release (the comment above: PARTY_REPORT, FARM_REPORT,
    with their guards), or None."""
    for t in texts:
        for c in clauses(str(t or "")):
            ps = parts(c) or [c]
            for rx in (PARTY_REPORT, FARM_REPORT):
                for m in rx.finditer(c):
                    if REPORT_DENIED.search(m.group(0)) or OTHER_OWNER.search(c[max(0, m.start() - 40):m.end()]):
                        continue
                    if OTHER_SOURCE.search(c, m.start()):
                        continue                # another operation is the source ("Property owner called about manure
                        #                         runoff from the farm next door into her pond")
                    if not (WASTE_NAMED.search(c) or RELEASE_NAMED.search(c) or re.search(r"\breport$", m.group(0), re.I)):
                        continue                # a report of no release ("The operator reported that the tear was to
                        #                         be repaired"; "The consultant for the facility contacted the office
                        #                         and stated the property had been removed")
                    # the parts the words run through, and what is said before them in the sentence
                    pos, span = 0, []
                    for x in ps:
                        i = c.find(x, pos)
                        if i < 0:
                            continue
                        pos = i + len(x)
                        if i < m.end() and pos > m.start():
                            span.append(x)
                    if _told_by_other(" ".join(span) or m.group(0)):
                        continue
                    if re.search(r"\bcallers?\b", c[:m.start()], re.I) or third_party(c[:m.start()]):
                        continue
                    return m.group(0).strip()
    return party_finding(texts)


def party_finding(texts: list[str]) -> str | None:
    """The words in which a person the row names as the party responsible (party_names: "owned and operated by Mr. Jack
    Example", "Pat Example, the owner") saw or found a release ("Mr. Example observed wastewater discharging into Bear
    Creek"): the party's own account; or None. A person the row does not name so stays a private person
    (non_staff_finding)."""
    names = party_names(texts)
    if not names:
        return None
    who = re.compile(r"^\W*(?:(?:and|then|later|also),?\s+)*(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?(?:[A-Z][\w'’-]+\s+)?"
                     r"(?-i:" + "|".join(map(re.escape, sorted(names))) + r")\b")
    for t in texts:
        for c in clauses(str(t or "")):
            for x in parts(c) or [c]:
                m = FINDING_VERB.search(x)
                if not m or not who.match(x[:m.start()]) or not release_named(x):
                    continue
                if re.search(r"[,;]|\b(?:that|where|when|who|which)\b", x[who.match(x).end():m.start()], re.I):
                    continue                    # the name is not the verb's own subject
                if NEGATION_W.search(x) or HEDGE.search(x) or third_party(x):
                    continue
                return x[:m.end()].strip()
    return None


# an official who is not the agency's staff: a sheriff, a deputy, the police, a fire department, a road crew, a state's
# DOT (OFFICIAL); another agency's initials, as a subject or before its staff ("ODOT reported ...", "ODA staff
# observed ...", "TPWD observed ..."); a named person of another agency ("Sam Example of BES"; initials a whole word,
# never "... of the SPILL"); a city's, a county's or a state's official
_ACRONYM = (r"(?-i:(?:[A-Z]|Mo|Tx|Mn|Penn){0,3}(?:DOT|DA|DFW|DFG|WD|SP|HP|DNR|DEQ|DEP|DEC|DEM|EPA|ES|FWS|DOH|DH|DPH|OEM|"
            r"EMA|EMS|PD|FD|SO|CS|DC|DWR|DWQ|BLM|USDA|NRCS|USGS|DOA|DOC|DOI|ACE|COE))")
NOT_AGENCY = {"RP", "PRP", "NRC", "OERS", "LLC", "INC", "CAFO", "CAFOS", "AFO", "NOV", "NOVS", "NPDES", "CNMP", "BMP",
              "BMPS", "GPS", "ATV", "HWY", "MP", "AM", "PM", "US", "USA", "UT", "WOS", "NE", "NW", "SE", "SW", "ID",
              "NA", "OK", "TBD", "PPE", "II", "III", "IV", "CO", "RD", "ST", "AVE", "TV", "PH", "BOD", "TSS", "NH",
              "DO", "ER", "UTV", "MOU", "MS", "MR", "DR", "MRS", "SPCC", "FYI", "ASAP", "EST", "CST", "CDT", "MST",
              "MDT", "PST", "PDT", "EDT", "HRS", "ML", "MG", "GAL", "GALS", "LBS", "AKA", "DBA", "CR", "FM", "SH",
              "SR", "IH", "LMU", "LMUS", "RCS", "RCSS", "BOD", "TDS", "NH", "TCEQ", "CCI", "NOE", "AO"}
OFFICIAL_WHO = (rf"{OFFICIAL}|{_PERSON}\s*,?\s+(?:of|with|from)\s+(?:the\s+)?(?P<pa>{_ACRONYM})\b|"
                rf"(?P<sa>{_ACRONYM})\s+(?:staff|personnel|inspectors?|investigators?|crews?|officers?|officials?|"
                r"agents?|representatives?|employees?|dispatch(?:ers?)?|incident\s+response|biologists?|wardens?)|"
                r"(?:city|county|state|federal|municipal|town|village|township)\s+(?:[\w-]+\s+){0,3}?(?:officials?|"
                r"inspectors?|officers?|agents?|employees?|crews?|staff|personnel)|"
                rf"^\W*(?:[\d:/]+\s*(?:hrs?|[AP]\.?M\.?)?\s*[-:,]?\s*)?(?:the\s+)?(?P<ha>{_ACRONYM})(?=\s+(?:had\s+|has\s+)?"
                r"(?:found|observed|confirmed|located|verified|noticed|discovered|saw|documented|identified|traced|"
                r"reported|called|notified|responded|arrived|investigated|inspected|visited|checked)\b)")
# an official as the subject of a report or a finding: being on scene, responding, arriving, visiting or checking is
# neither ("POLICE AND FIRE WERE ONSCENE", "The fire department responded to the manure spill"); a finding after the
# visit is one ("The deputy arrived and found manure flowing into the ditch")
_OFFICIAL_SEEN = (r"found|observed|confirmed|located|verified|noticed|discovered|saw|documented|identified|traced|"
                  r"reported|reports|called|notified")
OFFICIAL_SAID = re.compile(rf"\b(?P<who>{OFFICIAL_WHO})(?P<gap>[^.;]{{0,60}}?)\b(?P<seen>{_OFFICIAL_SEEN})\b", re.I)
# an official the subject of a sentence, after a short preamble of time ("As of 15:00, Sam Example of BES was checking
# the site out"), is the "he", "she" or "they" who reports or finds in the next ("He found that the material left a
# stain for about two blocks")
OFFICIAL_HEAD = re.compile(rf"^\W*(?:[\w\s:]{{0,30}},\s*)?(?:the\s+)?(?P<h>{OFFICIAL_WHO})", re.I)
PRONOUN_SEEN = re.compile(rf"^\W*(?:(?:and|then|later|also),?\s+)*(?P<p>he|she|they)\b(?:\s+[\w-]+){{0,2}}?\s+"
                          rf"(?P<seen>{_OFFICIAL_SEEN})\b", re.I)
# another's account told by the official: after its verb ("reported that a citizen saw ...", "reported that they had
# received a concern"), or between ("The sheriff reported that a citizen saw ..."); and what is still to come
OFFICIAL_RETOLD = re.compile(rf"^\s*(?:that\s+)?(?:(?:a|an|the|one)\s+)?(?:(?:[\w-]+\s+)?(?:{THIRD_PARTY})|callers?|"
                             r"individual|reporting\s+party|concerns?|complaints?)\b|"
                             r"^\s*(?:that\s+)?(?:he|she|they|it|staff)\s+(?:had\s+|has\s+|have\s+)?received\b", re.I)
OFFICIAL_GAP_TOLD = re.compile(rf"\b(?:reported|reports|said|says|stated|{STATES}|told|advised|indicated)\s+(?:that\s+)?"
                               rf"(?!(?:he|she|they|staff|it)\b)\w+|\b(?:{THIRD_PARTY}|callers?)\b", re.I)
OFFICIAL_AHEAD = re.compile(r"\b(?:will|would|shall|to\s+(?:investigate|confirm|determine|verify|see)|on\s+the\s+way|"
                            r"en\s+route|in\s+route|is\s+responding|are\s+responding|advised)\b", re.I)


# a third person's call in the row: an official who only reports, calls or notifies passes that call on ("ODOT reported
# manure spilled into Bear Creek. A motorist called it in." is the motorist's account); an official who finds or sees
# reports what he or she saw ("A citizen called. ODA staff observed manure flowing into Bear Creek.")
_CALLER_WORD = rf"(?:{THIRD_PARTY}|callers?)"
CALLED_IN = re.compile(rf"\b{_CALLER_WORD}\b[^.;]{{0,40}}?\b(?:called|calls|phoned|reported|reports|notified|contacted|"
                       rf"complained|alerted|flagged)\b|"
                       rf"\b(?:calls?|reports?|tips?|complaints?)\s+(?:(?:was|were)\s+(?:[\w-]+\s+){{0,2}}?)?"
                       rf"(?:from|by)\s+(?:(?:a|an|the|one)\s+)?(?:[\w-]+\s+)?{_CALLER_WORD}\b|"
                       rf"\b{_CALLER_WORD}(?:'s|’s)\s+(?:call|report|complaint|tip)\b", re.I)
_PASSED_ON = re.compile(r"^(?:reported|reports|called|notified)$", re.I)
# the fourth case of who speaks, an official's own report (the agency's record of a reported spill): True reads it
# (official_report), False leaves an official's report to the other cases
OFFICIAL_CASE = True


def called_in(texts: list[str]) -> str | None:
    """The words of a third person's call in a row's texts (CALLED_IN), never one a negation reaches ("No citizen
    called"), or None."""
    for t in texts:
        for c in clauses(str(t or "")):
            for p in parts(c) or [c]:
                for m in CALLED_IN.finditer(p):
                    if not _negated_before(p[:m.start()]):
                        return m.group(0)
    return None


def official_report(texts: list[str], agency: tuple[str, ...] = ()) -> str | None:
    """The words in which an official who is not the agency's staff reports or finds (the comment above), or None: the
    official the subject of the report or the finding (OFFICIAL_SAID), which names the waste or a release in its part;
    an official on scene, responding or arriving reports nothing ("POLICE AND FIRE WERE ONSCENE"). Initials count only
    in a text that is not written in capitals, and never the agency's own (agency, OWN_WORDS) or a word of NOT_AGENCY.
    An official who only reports, calls or notifies where a third person's call is in the row passes that call on
    (called_in) and is none. A part that opens on its verb carries the official of the part before it ("The deputy
    arrived and found manure flowing into the ditch"), and a sentence that opens on "he", "she" or "they" the official
    the sentence before is about (OFFICIAL_HEAD, PRONOUN_SEEN)."""
    ours = set(agency) | set(re.findall(r"[A-Z]{2,6}", STAFF_INITIALS)) | {"MoDNR"}
    call = called_in(texts)

    def passes(x: str, m: re.Match, gap: str, after: str) -> bool:
        obj = re.split(r"\s*[,;]|\s+(?:and|but)\s+", after, maxsplit=1)[0]
        if REPORT_DENIED.search(gap) or REPORT_DENIED.search(obj) or OFFICIAL_AHEAD.search(gap + " " + obj):
            return False
        if OFFICIAL_RETOLD.search(after) or OFFICIAL_GAP_TOLD.search(gap) or HEDGE.search(obj):
            return False
        if not (WASTE_NAMED.search(x) or RELEASE_NAMED.search(x)):
            return False
        return not (call and _PASSED_ON.match(m.group("seen")))   # a report that rests on a third person's call

    def ours_or_caps(m: re.Match, caps: bool) -> bool:
        initials = [m.group(g) for g in ("pa", "sa", "ha") if m.group(g)]
        return bool(initials) and (caps or any(a in ours or a.upper() in NOT_AGENCY for a in initials))
    for t in texts:
        caps = caps_text(t)
        head = None
        for c in clauses(str(t or "")):
            ps = [x for x, _ in relayed_parts(c)]
            said = PRONOUN_SEEN.match(ps[0]) if head and ps and not RELAYED.search(ps[0]) else None
            if said and passes(ps[0], said, ps[0][said.end("p"):said.start("seen")], ps[0][said.end():]):
                return f"{head} ... {ps[0][said.start('p'):said.end()]}"
            h = OFFICIAL_HEAD.match(c)
            head = h.group("h").strip() if h and not ours_or_caps(h, caps) and not SPEECH.search(c[:h.start("h")]) \
                else None
            for k, x in enumerate(ps):
                if RELAYED.search(x):
                    continue
                lead = ps[k - 1] if k and BARE_PREDICATE.match(x) and not RELAYED.search(ps[k - 1]) else ""
                s = f"{lead} and {x}" if lead else x
                for m in OFFICIAL_SAID.finditer(s):
                    if m.start("seen") < len(s) - len(x) or ours_or_caps(m, caps):
                        continue                # the part before's own report, read as its own part
                    if SPEECH.search(s[:m.start()]):
                        continue                # another's words tell of the official ("He further stated that a
                        #                         deputy from the sheriff's office visited him")
                    if passes(x, m, m.group("gap"), s[m.end():]):
                        return s[m.start():m.end()].strip()
    return None


# a preamble of time or place before the staff subject ("Upon arrival in the area (17:30) the investigator observed
# ...", "Upon investigation of the dairy, investigators found ...", "During the investigation, the investigator
# discovered ...")
PREAMBLE = (r"(?:(?:upon|during|after|following|on|while|when)\s+(?:(?!(?:the\s+)?(?:" + STAFF_NOUN +
            r")\b)[\w()/:.'’#-]+,?\s+){0,10}?)?")
# the agency's staff named in its texts: "Mr. Pat Example, Investigator for the TCEQ ...", "Pat Example and Sam Example
# of the TCEQ San Angelo Region Office investigated ...", "the investigators, Pat Example and Sam Example, observed ...",
# "Environmental Investigator, Sam Example"; their surnames are the staff's afterwards ("Mr. Example arrived ...")
_NOT_A_NAME = (r"(?!(?:The|An?|And|Environmental|Field|Regional|Investigators?|Inspectors?|Staff|Upon|During|On|In|"
               r"At|Region|Office|County)\b)")
_NAMED_ONE = (rf"(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?{_NOT_A_NAME}(?-i:[A-Z][a-z][\w'’-]*)(?:\s+(?-i:[A-Z]\.))?"
              rf"(?:\s+{_NOT_A_NAME}(?-i:[A-Z][a-z][\w'’-]*))?")
_NAMED_SET = rf"{_NAMED_ONE}(?:\s*,?\s+and\s+{_NAMED_ONE})?"
# "Sam Example, TCEQ investigator, arrived", "investigated by Sam Example, a TCEQ Example Region water quality
# investigator"
STAFF_NAME_SAID = (rf"(?P<a>{_NAMED_SET})\s*,?\s+(?:(?:the|an?)\s+)?(?:(?:(?-i:{{initials}})\s+)(?:[\w-]+\s+){{0,5}}?|"
                   r"(?:(?:environmental|field|regional)\s+)?)(?:investigators?|inspectors?)\b|"
                   rf"(?:investigators?|inspectors?)\s*,?\s+(?P<b>{_NAMED_SET})\b|"
                   rf"(?P<c>{_NAMED_SET})\s+(?:of|with|from)\s+(?:the\s+)?(?-i:{{initials}})\b|"
                   rf"\b(?:investigated|inspected)\s+by\s+(?P<d>{_NAMED_SET})\b")


# the party responsible named in a row's texts: "owned and operated by Mr. Jakob 'Jack' Example", "Pat Example, the
# owner", "the operator, Mr. Example"; never an owner the third-party words name ("Pat Example, the neighboring property
# owner")
_PARTY_NAMED = (rf"(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?{_NOT_A_NAME}(?-i:[A-Z][a-z][\w'’-]*)"
                rf"(?:\s+['\"‘“](?-i:[A-Z][a-z]+)['\"’”])?"
                rf"(?:\s+(?-i:[A-Z]\.))?(?:\s+{_NOT_A_NAME}(?-i:[A-Z][a-z][\w'’-]*)){{0,2}}")
_PARTY_ROLE = (r"(?:owners?|operators?|owner/operators?|owner\s+and\s+operator|managers?|producers?|permittees?|"
               r"responsible\s+party)")
PARTY_NAME_SAID = re.compile(
    rf"\b(?:owned|operated)\s+(?:and\s+(?:operated|owned)\s+)?by\s+(?P<a>{_PARTY_NAMED})|"
    rf"(?P<b>{_PARTY_NAMED})\s*,\s+(?:the\s+|an?\s+)?(?P<r>(?:[\w'’-]+\s+){{0,2}}?){_PARTY_ROLE}\b|"
    rf"\b(?:the\s+)?{_PARTY_ROLE}\s*,?\s+(?P<c>(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+{_PARTY_NAMED}|{_PARTY_NAMED}\s*,)", re.I)


def party_names(texts: list[str]) -> set[str]:
    """The surnames of the party responsible its texts name (PARTY_NAME_SAID)."""
    out = set()
    for t in texts:
        if caps_text(t):
            continue
        for m in PARTY_NAME_SAID.finditer(str(t or "")):
            if m.group("r") and OTHER_OWNER.search(m.group("r")):
                continue
            said = (m.group("a") or m.group("b") or m.group("c") or "").rstrip(" ,")
            last = re.findall(r"(?-i:[A-Z][a-z][\w'’-]*)", re.sub(r"['\"‘“][A-Z][a-z]+['\"’”]", " ", said))
            if last and last[-1] not in {"The", "An", "And", "Mr", "Mrs", "Ms", "Miss", "Dr"}:
                out.add(last[-1])
    return out


def staff_names(texts: list[str], agency: tuple[str, ...] = ()) -> set[str]:
    """The surnames of the agency's staff its texts name (STAFF_NAME_SAID)."""
    names = "|".join(re.escape(a) for a in agency if a)
    rx = re.compile(STAFF_NAME_SAID.replace("{initials}", names + ("|" if names else "") + STAFF_INITIALS +
                                            r"|Mo\s*DNR"), re.I)
    out = set()
    for t in texts:
        if caps_text(t):
            continue
        for m in rx.finditer(str(t or "")):
            said = m.group("a") or m.group("b") or m.group("c") or m.group("d")
            for one in re.split(r"\s*,?\s+and\s+", said):
                last = re.findall(r"(?-i:[A-Z][a-z][\w'’-]*)", one)
                if last and last[-1].lower() not in {"the", "an", "and", "environmental", "field", "regional"}:
                    out.add(last[-1])
    return out


# the agency's own inquiry as the subject of a finding ("The investigation found tailwater run-off leaving the LMU", as
# OWN_VOICE reads "investigation ... found")
OWN_INQUIRY = (r"(?:(?:complaint|site|follow-?up)\s+)?(?:investigation|inspection)(?=\s+(?:also\s+)?(?:found|revealed|"
               r"showed|confirmed|documented|determined|noted|identified|observed)\b)")
# the farm's own application of its waste: what flows or runs from a pivot, a gun or a sprinkler, or on an application
# field, is no release beyond it unless the words say it left the field or reached a water, a ditch, a road or a
# neighbour's land (release_beyond); a discharge, a spill, an overflow, a leak or runoff is a release
APPLICATION = re.compile(r"\b(?:pivots?|(?:reel|big|end|travell?ing)\s+guns?|sprinklers?|irrigat\w*|"
                         r"land[-\s]+appli\w*|appli(?:ed|cation)\s+(?:fields?|areas?|sites?)|(?-i:LMUs?))\b", re.I)
FLOW_WORD = re.compile(r"^(?:flowing|running|draining|entering)$", re.I)


def staff_finding(texts: list[str], agency: tuple[str, ...] = ()) -> str | None:
    """The agency's own parts that record what its staff saw, measured or confirmed of a release (the comment above),
    quoted; or None. agency: the agency's own names as the row writes them ("TCEQ"), beside the general staff words;
    another agency named as the subject ("TPWD observed dead fish ...") finds nothing for this one."""
    token = _staff_known(texts, agency)
    try:
        return _staff_finding(texts, agency)
    finally:
        _KNOWN_STAFF.reset(token)


def _staff_finding(texts: list[str], agency: tuple[str, ...] = ()) -> str | None:
    names = "|".join(re.escape(a) for a in agency if a)
    initials = names + ("|" if names else "") + STAFF_INITIALS + r"|Mo\s*DNR"
    named = (rf"{_PERSON}\s*,?\s+(?:of|with|from)\s+(?:the\s+)?(?-i:{initials})|"
             rf"{_PERSON}\s*,\s+(?:the|a|an)\s+(?:(?-i:{initials})\s+)?(?:{STAFF_NOUN})\s*,")
    lone = rf"(?:(?!(?:callers?|{THIRD_PARTY})\b)\w+\s+)?(?:{STAFF_NOUN})"
    known = staff_names(texts, agency)
    known_rx = (r"(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?(?:[A-Z][\w'’-]+\s+)?(?-i:" + "|".join(map(re.escape, sorted(known))) + ")"
                if known else None)
    subject = re.compile(rf"^\W*(?:[\d:]+\s*(?:[AP]\.?M\.?)?\s*[-:]?\s*)?(?:(?:and|then|later|also|upon\s+\w+),?\s+)*"
                         rf"{PREAMBLE}(?:the\s+)?(?:{named}|{known_rx + '|' if known_rx else ''}"
                         rf"(?:{names + '|' if names else ''}{lone}|i|we|{OWN_INQUIRY})\b)", re.I)
    others = re.compile(r"\b[A-Z]{2,6}\b")
    ours = set(agency) | set(re.findall(r"[A-Z]{2,6}", STAFF_INITIALS))
    said = []
    for t in texts:
        caps = caps_text(t)
        for c in clauses(t):
            carried = False
            for x, r in relayed_parts(c):
                head = subject.search(x)
                if head and not caps and any(a not in ours and a.upper() not in NOT_AGENCY
                                             for a in others.findall(x[:head.end()])):
                    head = None                 # another agency's initials as the subject
                if head:
                    fv = FINDING_VERB.search(x, head.end())
                    if fv and RELATIVE.search(x[head.end():fv.start()]):
                        head = None             # a finding of a relative clause ("... where discharges were documented
                        #                         in the past"), not the subject's
                bare = bool(FINDING_VERB.match(x.strip()))
                ok = bool(head) or (carried and bare)
                carried = bool(head) or (carried and bare)
                if r or not ok or not FINDING_VERB.search(x) or not release_named(x):
                    continue
                if NEGATION_W.search(x) or HEDGE.search(x) or third_party(x, owner_places=True) or \
                        re.search(r"\bunable\b", x, re.I):
                    continue                    # a third party who speaks; "on to an adjacent landowners property" and
                    #                             "beside the complainant's house" are places
                if APPLICATION.search(x) and not release_beyond(x) and \
                        all(FLOW_WORD.match(m.group(0)) for m in RELEASE_NAMED.finditer(x)):
                    continue                    # the farm's own application ("observed wastewater flowing from a pivot
                    #                             in LMU 1A")
                said.append(x)
    return ". ".join(dict.fromkeys(said)) or None


def who_speaks(own: list[str], account: list[str], agency: tuple[str, ...] = ()) -> tuple[str | None, str | None]:
    """(case, words) of a row (comment above): own the agency's own texts, account the texts that tell the report as
    it came in (a caller's description, a complaint's nature; its parts with a staff subject count as the agency's
    finding), agency the agency's own names. The words quote what decided the case."""
    token = _staff_known(own + account, agency)
    try:
        return _who_speaks(own, account, agency)
    finally:
        _KNOWN_STAFF.reset(token)


# a finding in the passive or with no subject, in the agency's own texts (its comment, its action), is the agency's ("A
# discharge was observed and sampled.", "During the investigation, evidence of a discharge of feedlot wastewater ... was
# observed"); never one done by someone ("... by the neighbor"), one a relative clause or the past holds ("... where
# discharges were documented in the past"), nor one denied or hedged. The release found goes beyond the farm's own
# application of its waste (RELEASE_BEYOND, PLACE_BEYOND): a discharge, a spill, an overflow, a leak, a washout, or the
# waste flowing or running into a water, a ditch or another conduit, off the property or onto a road or a neighbouring
# place; never "flowing south and west from the point of application" or "flowing across the field". A denial of a
# discharge in the agency's own texts of the row (DISCHARGE_DENIED: "No conclusive evidence of a discharge from LMU1 was
# found", "No discharge was observed") cancels it.
RELEASE_BEYOND = re.compile(r"\b(?:discharg\w*|spill\w*|overflow\w*|overtop\w*|leak\w*|wash-?outs?|washed\s+out)\b",
                            re.I)
_ROAD = r"(?:[\w-]+\s+){0,2}?(?:roads?|roadways?|highways?|hwy|streets?|(?-i:CR|FM|SH|US)\b|county\s+roads?)"
_OFF_SITE = (r"\boff(?:\s+of)?\s+(?:the\s+|its\s+|their\s+|this\s+)?(?:[\w-]+\s+)?(?:site|propert(?:y|ies)|"
             r"facility|premises|farm|dairy|lmus?)\b|"
             r"\bleaving\s+(?:the\s+)?(?:site|property|facility|premises|farm|dairy)\b")
_BEYOND_PLACE = (rf"\s+{_ART}(?:{REACHED_WATER}|{CONDUIT}|{_ROAD}\b|(?:neighbou?r\w*|adjacent|adjoining)"
                 rf"(?:'s|’s|s'|s’)?\s+(?:[\w-]+\s+)?(?:propert\w+|lands?|fields?|pastures?))")
PLACE_BEYOND = re.compile(rf"{_OFF_SITE}|\b(?:on\s*to|into|in\s+to|to|across|onto|entering|reaching|reached|entered|"
                          rf"enters|reach(?:es)?){_BEYOND_PLACE}", re.I)
# the path of the waste or a flow found beyond the farm, its words of motion into or onto the place ("in a trail leading
# onto a neighbor's property", "flow from the trench into Water Hole Creek"; never "too close to the road")
PATH_BEYOND = re.compile(rf"{_OFF_SITE}|\b(?:on\s*to|into|in\s+to|onto|entering|reaching|reached|entered|enters|"
                         rf"reach(?:es)?){_BEYOND_PLACE}", re.I)
_RELEASE_NOUN = r"(?:discharg\w*|releases?|spill\w*|overflow\w*|run-?off)"
DISCHARGE_DENIED = re.compile(
    rf"\b(?:{_NO}|not|never|without)\b[^.;]{{0,40}}?\b{_RELEASE_NOUN}\b[^.;]{{0,60}}?\b(?:observed|found|noted|seen|"
    rf"detected|documented|confirmed|evident|occurred)\b|"
    rf"\b{_RELEASE_NOUN}\b[^.;]{{0,40}}?\b(?:was|were|is|are|has|have)\s*(?:not|never|n['’]t)\s+(?:been\s+)?(?:observed|"
    rf"found|noted|seen|detected|documented|confirmed)\b|"
    rf"\b(?:did|does|do|could)\s*(?:not|n['’]t)\s+(?:observe|find|note|see|detect|document|confirm)\s+(?:an?\s+|any\s+)?"
    rf"(?:[\w-]+\s+){{0,2}}?{_RELEASE_NOUN}\b", re.I)


def release_beyond(x: str) -> bool:
    """Whether a part names a release beyond the farm's own application of its waste (the comment above)."""
    return bool(RELEASE_BEYOND.search(x) or PLACE_BEYOND.search(x))


def discharge_denied(own: list[str]) -> str | None:
    """The first part of the agency's own texts that denies a discharge was found (DISCHARGE_DENIED), or None."""
    for t in own:
        for c in clauses(str(t or "")):
            for x, r in relayed_parts(c):
                if not r and DISCHARGE_DENIED.search(x):
                    return x
    return None


# a flow is the waste's only from a source of the waste system named in its part: a place of the waste system
# (WASTE_PLACE), a trench, an RCS or an LMU, a process or production area, tailwater or process water, a lot, a pen, a
# barn or the animals (LOT_WORD); never with a roof named, nor plain water's or clean water's flow ("Clean water flow
# from the roof gutters into the ditch was observed", "Water flow into the creek was observed", "Evidence of flow from
# the culvert onto the road was noted")
FLOW_SOURCE = re.compile(rf"{WASTE_PLACE.pattern}|\b(?:trench(?:es)?|(?-i:RCS|LMU)s?|retention\s+control\s+structures?|"
                         rf"(?:process|production)\s+areas?|tail\s*-?\s*waters?|(?:wash|process)\s*-?\s*waters?)\b|"
                         rf"{LOT_WORD.pattern}", re.I)


def _found_on_its_way(x: str) -> bool:
    """Whether a part names the waste, or a flow from a source of the waste system (FLOW_SOURCE), on its way beyond the
    farm (PATH_BEYOND); never clean or plain water's (_bare_water, _clean_spans)."""
    if not PATH_BEYOND.search(x) or _bare_water(_subject(x), x):
        return False
    clean = _clean_spans(x)

    def kept(m: re.Match) -> bool:
        return not any(a <= m.start() < b for a, b in clean)
    if any(kept(m) for m in WASTE_NAMED.finditer(x)):
        return True
    return bool(not re.search(r"\broof", x, re.I) and FLOW_SOURCE.search(x) and
                any(kept(m) for m in re.finditer(r"\bflows?\b", x, re.I)))


PASSIVE_FINDING = re.compile(r"\b(?:was|were|been|is|are)\s+(?:\w+ly\s+)?(?:observed|noted|found|documented|confirmed|"
                             r"detected|photographed|sampled|witnessed|verified|identified|seen|discovered)\b", re.I)
PAST_TIME = re.compile(r"\bin\s+the\s+past\b|\bpreviously\b|\bhistorically\b|"
                       r"\b(?:previous|prior|earlier|last)\s+(?:occasions?|years?|inspections?|investigations?|"
                       r"investigation\s+reports?|reports?|visits?)\b", re.I)


def passive_finding(own: list[str]) -> str | None:
    """The parts of the agency's own texts with a finding in the passive and a release or the waste named (the comment
    above), quoted; or None."""
    said = []
    for t in own:
        for c in clauses(str(t or "")):
            for x, r in relayed_parts(c):
                m = PASSIVE_FINDING.search(x)
                if r or not m or not (release_named(x) or _found_on_its_way(x)):
                    continue                    # a release named, as a staff finding needs ("Several piles of soil and
                    #                             manure were observed" is none), or the waste or a flow from the waste
                    #                             system found on its way beyond the farm ("Wastewater was observed
                    #                             standing in pools ... in a trail leading onto a neighbor's property",
                    #                             "Evidence of recent flow from the trench into Water Hole Creek was
                    #                             noted")
                if re.search(r"\bby\b", x[m.end():], re.I) or RELATIVE.search(x[:m.start()]) or PAST_TIME.search(x):
                    continue
                if SPEECH.search(x):
                    continue                    # what a report says ("Also reported was tail-water run-off from the LMU
                    #                             was noted")
                if NEGATION_W.search(x) or HEDGE.search(x) or third_party(x) or re.search(r"\bunable\b", x, re.I):
                    continue
                if not release_beyond(x):
                    continue                    # the farm's own application ("The wastewater was noted to be flowing
                    #                             south and west from the point of application")
                said.append(x)
    if said and discharge_denied(own):
        return None                     # "No conclusive evidence of a discharge from LMU1 was found."
    return ". ".join(dict.fromkeys(said)) or None


def _who_speaks(own: list[str], account: list[str], agency: tuple[str, ...] = ()) -> tuple[str | None, str | None]:
    found = staff_finding(own + account, agency) or passive_finding(own)
    if found:
        return "agency", found
    w = water_reached_own([], own)
    if w["answer"] == "yes":
        return "agency", w["words"]
    texts = [str(t or "") for t in own + account]
    party = party_report(texts)
    if party:
        return "party", party
    official = official_report(texts, agency) if OFFICIAL_CASE else None
    if official:
        return "official", official
    for t in texts:
        word = third_party(t)
        if word:
            return "other", word
    for t in texts:
        for c in clauses(t):
            for x, _ in relayed_parts(c):
                seen = non_staff_finding(x)
                if seen:
                    return "other", seen
    return None, None


# A spill log's record (log_account) whose report came from someone other than the responsible party: its incident
# statement opens on a third party's report (THIRD_PARTY_OPEN: "Anonymous caller reported ...", "A citizen called ...",
# "A complaint was taken ...", "FO 1 was contacted concerning a complaint ...", "Received a call from a neighbor ...",
# "Caller reported that <the responsible party> is pumping manure ...") or says so later ("Caller's husband witnessed
# the incident", "This spill report is associated with complaint #22629"), or opens on an official's report (an
# official as the subject: "DOT road crew observed water discharging from a drain tile", "Sheriff's office called
# concerning a report of manure on the road"). The account is the statement's sentences up to the first one in the
# field office's own voice (OWN_VOICE: I, we, staff, DNR, the field office, "Upon arrival ...", staff who visited,
# inspected, investigated or responded); an official's account told later ("According to reports from a County
# Sheriff's Deputy on-scene ...") is its parts. The account is out of the water reading, and so is a medium the
# field office coded on it; what reached a water needs the field office's own words.
# The kind:
#   - an official's report, or a finding of the field office's own (a text with a verb of finding or a visit and a
#     part that names the waste or a release without a negation, a hedge or a third party: "Upon arrival I learned that
#     ... contractors damaged a pipe carrying manure"), or the operator's own statement ("Owner stated dirt was not
#     properly backfilled"): the field office's record;
#   - else, with a third party's report: a complaint;
#   - else (the report is the farm's own, or the record does not say): the field office's record, as before.
# "Caller" alone decides nothing: the caller of a spill log is usually the farm or its hauler.
_DATE = r"(?:\(\d{1,2}/\d{1,2}/\d{2,4}\)\s*)?"
THIRD_PARTY_OPEN = re.compile(rf"^\W*{_DATE}(?:per\s+[^,:;.]{{1,40}}?(?:,|-|:)\s*)?(?:per\s+)?(?:(?:a|an|the|one)\s+)?"
                              rf"(?:(?:{THIRD_PARTY})\b|(?:\w+\s+){{0,4}}?(?:received|took|taken|was\s+contacted)\s+"
                              r"(?:a\s+|an\s+)?(?:call|complaint|report|tip|page)?\s*(?:from|of|concerning|about|"
                              rf"regarding)\s+(?:a\s+|an\s+|the\s+)?(?:\w+\s+){{0,2}}?(?:{THIRD_PARTY})\b|"
                              rf"(?:\w+\s+){{0,4}}?(?:received|took|taken)\s+(?:an?\s+)?(?:{THIRD_PARTY})\s+"
                              r"(?:call|complaint|report|tip)|"
                              r"(?:a\s+)?complaint\s+(?:was\s+)?(?:received|taken|filed|made))", re.I)
THIRD_PARTY_LATER = re.compile(rf"\b(?:caller'?s?\s+(?:husband|wife|son|daughter|father|mother|friend|neighbou?r)|"
                               rf"(?:a|an|the)\s+(?:downstream\s+)?(?:{THIRD_PARTY})\s+(?:\w+\s+)?(?:called|reported|"
                               r"noticed|saw|observed|contacted|notified|witnessed|complained|discovered|came\s+upon|"
                               r"was\s+out)|(?:reported|called\s+in)\s+(?:\w+\s+){0,3}?by\s+(?:a|an|the)\s+(?:downstream\s+)?"
                               rf"(?:{THIRD_PARTY})|associated\s+with\s+(?:a\s+)?complaint|complaint\s*(?:#|no\.?)\s*\d)",
                               re.I)
CALLER_OPEN = re.compile(rf"^\W*{_DATE}(?:(?:a|an|the)\s+)?caller\s+(?:re\w+|stated|said|called)\s+(?:that\s+)?", re.I)
OFFICIAL_OPEN = re.compile(rf"^\W*{_DATE}(?:per\s+[^,:;.]{{1,40}}?(?:,|-|:)\s*)?(?:(?:a|an|the)\s+)?(?:\w+\s+)?"
                           rf"{OFFICIAL}(?:'s|’s)?\s+(?:\w+\s+){{0,2}}?(?:observed|reported|called|noticed|found|"
                           r"contacted|notified|responded|discovered|saw)\b", re.I)
OFFICIAL_TOLD = re.compile(rf"\baccording\s+to\s+(?:\w+\s+){{0,3}}?(?:from\s+)?(?:a|an|the)?\s*(?:\w+\s+)?{OFFICIAL}",
                           re.I)
OFFICIAL_FOUND = re.compile(rf"\b{OFFICIAL}\b[^.;]{{0,40}}?\b(?:found|confirmed|observed|located|verified|reported|"
                            r"responded|mobilized|arrived|investigated|validated)\b", re.I)
# a report that came from an official ("Complaint was received from the Monroe County Sheriffs office")
OFFICIAL_FROM = re.compile(rf"\b(?:from|by)\s+(?:the\s+|a\s+)?(?:\w+\s+){{0,3}}?{OFFICIAL}", re.I)
OWN_VOICE = re.compile(rf"^\W*{_DATE}(?:per\s+[^,:;.]{{1,40}}?(?:,|-|:)\s*)?(?:upon\s+(?:my\s+|our\s+)?arrival|"
                       rf"(?:{OWN_WORDS})\b)|\b(?:visited|inspected|investigated|responded|arrived|conducted)\b|"
                       r"\b(?:was|were)\s+(?:confirmed|observed|documented|detected|validated)\b|"
                       r"\binvestigation\s+(?:showed|revealed|found|ensued|confirmed)\b", re.I)
VISIT = re.compile(r"\b(?:visited|inspected|investigat\w+|responded|arrived|arrival|conducted|site\s+visit)\b", re.I)
OPERATOR_SAID = re.compile(r"(?:\b(?:owner|operator|responsible\s+party|applicator|farmer|producer|manager|hauler|"
                           r"employee|facility|site\s+contact)s?\b|(?-i:\bR\.P\.|\bRP\b))[^.;]{0,30}?\b(?:stated|said|"
                           r"indicated|explained|reported|confirmed|called|told)\b", re.I)



def _affirms(x: str) -> bool:
    """Whether a part names the waste, a release or ammonia found in plain words: no negation, no hedge, no third
    party, never "unable to find"."""
    return bool(WASTE_NAMED.search(x) or RELEASE_NAMED.search(x) or re.search(r"\bammonia\b", x, re.I)) and \
        not NEGATION_W.search(x) and not HEDGE.search(x) and not THIRD_PERSON.search(x) and \
        not re.search(r"\bunable\b|\bzero\b", x, re.I)


def log_account(texts: list[str], names: list[str] | None = None) -> dict:
    """{case, words, account, texts} of a spill log's record (the comment above). texts: the incident statement, then
    each staff note; names: the operation's names as the record gives them (the responsible party, the site). case:
    "other" (a third party's account and nothing else: a complaint), "official", "agency", "party" (the field
    office's record, the report another's) or None (the report is the farm's own or not said); words: the opening
    words that decided; account: the statement's sentences that are the report as it came in; texts: what the water is
    read on (the account taken out, and an official's account told later)."""
    narrative = str(texts[0] or "") if texts else ""
    sentences = clauses(narrative)
    first = sentences[0] if sentences else ""
    third = THIRD_PARTY_OPEN.search(first)
    if not third:
        c = CALLER_OPEN.search(first)
        if c and any(n and len(n) > 3 and n.lower() in first[c.end():].lower() for n in names or []):
            third = c
    official = OFFICIAL_OPEN.search(first) or OFFICIAL_FROM.search(first)
    if official:
        third = None
    later = None if third or official else THIRD_PARTY_LATER.search(narrative)
    opened = official or third or later
    tokens = [w for n in names or [] for w in re.findall(r"[A-Z][a-z]{3,}", n or "")
              if w.lower() not in {"farm", "farms", "dairy", "pork", "manure", "spill", "road", "surface", "water",
                                   "site", "home", "unit", "llc"}]

    def party_said(t: str) -> bool:
        return any(OPERATOR_SAID.search(x) for x, _ in relayed_parts(t)) or bool(OFFICIAL_FOUND.search(t)) or \
            any(re.search(rf"\b{re.escape(n)}\b[^.;]{{0,60}}?\b(?:stated|said|indicated|explained|confirmed|"
                          r"called|reported)\b", t) for n in tokens)
    account = []
    if opened:
        for s in sentences:
            if account and (OWN_VOICE.search(s) or party_said(s)):
                break                   # the field office, the operator or an official speaks
            account.append(s)
    rest = [s for s in sentences if s not in account]
    told = [x for t in [". ".join(rest)] + list(texts[1:]) for x, _ in relayed_parts(t) if OFFICIAL_TOLD.search(x)]
    water = [t for t in ([". ".join(rest)] if rest else []) + [str(t or "") for t in texts[1:]] if t.strip()]
    if told:
        water = [" ".join(x + "." for x, _ in relayed_parts(t) if x not in told) for t in water]
    out = {"case": None, "words": None, "account": account, "texts": water if opened or told else list(texts)}
    if not opened:
        return out
    out["words"] = opened.group(0).strip()
    if official:
        out["case"] = "official"
        return out
    own = [". ".join(rest)] + [str(t or "") for t in texts[1:]]
    for t in own:
        kept = [x for x, r in relayed_parts(t) if not r]
        if (VISIT.search(t) or any(FINDING_VERB.search(x) and not THIRD_PERSON.search(x) for x in kept)) and \
                any(_affirms(x) for x in kept):
            out["case"] = "agency"
            return out
        if party_said(t):
            out["case"] = "party"
            return out
    out["case"] = "other"
    return out


def account_only(texts: list[str], names: list[str] | None = None) -> str | None:
    """The opening words of a spill log's record that is only a third party's account (log_account case "other"), or
    None."""
    a = log_account(texts, names)
    return a["words"] if a["case"] == "other" else None


def animal_phrases(text: str | None) -> list[tuple[str, str]]:
    """[(animal, phrase)] of ANIMAL_PHRASE and ANIMAL_COORD in a text, in order, sentence by sentence (clauses):
    "liquid swine manure" -> ("swine", "swine manure"); "Hog and cattle manure" -> ("cattle", ...), ("swine", ...),
    the whole phrase quoted. A phrase that starts inside another's is part of it ("swine feedlot manure" is swine,
    never cattle too). An operation phrase counts only when the words right before it do not place it as a neighbour,
    a landmark or a distance (ANIMAL_PLACED), is not joined to one so placed ("near the dairy barn and hog barn",
    ANIMAL_JOINED) and the rest of its clause (the first of parts) does not deny its part
    (ANIMAL_UNINVOLVED); a waste phrase counts wherever it stands, unless the words right before it deny it ("this was
    not hog manure", ANIMAL_DENIED)."""
    out = []
    for c in clauses(text):
        found = [(m.start(), -m.end(), [a], m) for a, rx in ANIMAL_PHRASE.items() for m in rx.finditer(c)]
        found += [(m.start(), -m.end(), [a for a, rx in PHRASE_WORDS.items() if rx.search(m.group(0))], m)
                  for m in ANIMAL_COORD.finditer(c)]
        end, placed = -1, -1
        for s, neg_e, animals, m in sorted(found, key=lambda x: (x[0], x[1])):
            if s < end:
                continue
            end = -neg_e
            before = c[:s]
            if ANIMAL_DENIED.search(before):
                continue
            rest = _clause_rest(c, m.end())
            joined = placed >= 0 and ANIMAL_JOINED.fullmatch(c[placed:s]) and \
                len(_clause_rest(c, placed)) >= m.end() - placed and \
                not re.match(rf"\s*(?:{CLAUSE_VERB.pattern}|\b{RELEASE}\b)", rest, re.I)
            if m.group("op") and (ANIMAL_PLACED.search(before) or joined):
                placed = m.end()
                continue
            if m.group("op") and ANIMAL_UNINVOLVED.search(rest):
                continue
            out += [(a, re.sub(r"\s+", " ", m.group(0))) for a in dict.fromkeys(animals)]
    return out


def _clause_rest(sentence: str, pos: int) -> str:
    """The words after pos to the end of the part (parts) that holds the word before pos."""
    cur = 0
    for p in parts(sentence):
        i = sentence.find(p, cur)
        if i < 0:
            continue
        if i < pos <= i + len(p):
            return p[pos - i:]
        cur = i + len(p)
    return sentence[pos:]


def animal_of(material: str | None, party: str | None, facility: str | None,
              texts: list[str] | None = None) -> tuple[str, str | None]:
    """(animal, basis) by fixed words, never a model, from four sources in order; the first that names an animal
    decides, words of two animals in it -> mixed, none -> ("not stated", None):
      1. the material, by ANIMAL_WORDS ("Poultry litter" -> poultry);
      2. the page's texts (texts: the incident statement, then each staff note in the page's order), by ANIMAL_PHRASE:
         an animal word that qualifies the waste or the operation in its clause ("liquid swine manure" [219712],
         "liquid hog manure" [219133], "confinement cattle manure" [219397], "liquid confinement dairy manure"
         [219346], "swine manure (nursery)" [218723], "hog confinement" [219092]); "layer manure", "layer litter",
         "pullet manure" (poultry; "layer" only directly before a waste word); "feedlot runoff", "dairy runoff", "hog
         lot runoff" (runoff is a waste word for this rule); animal words joined before one waste or operation word
         ("Hog and cattle manure", "swine and dairy manure", "hog/cattle manure") name each animal, so mixed, the
         whole phrase quoted; the statement first, then the first note that names one. Counter-examples, no animal
         from the text: "about 500' from the Turkey River", "Hog Hollow Road", "Dairy Lane", "cattle were seen in the
         creek", "dead fish", "a layer of manure", "the hog barn's neighbour called" (an operation in the possessive
         is the neighbour's, not the release's source); an operation the clause places as a neighbour, a landmark or
         a distance ("Manure spilled near the neighbour's dairy farm", "across the road from a turkey barn", "next to
         the Smith hog site", "500 feet from a hog barn"; the words neighbour, neighbouring, adjacent, nearby, next to,
         near, across from, north, south, east or west of, downhill or upstream from, past the; "from the" only after
         a distance or a direction, so "Manure from the hog barn overflowed" names its source) or whose part the
         clause denies ("The neighboring hog confinement was not involved"); a waste phrase the clause denies ("this
         was not hog manure"). A waste phrase counts wherever else it stands ("Hog manure spilled near the neighbour's dairy
         farm": swine);
      3. the responsible party's name, by ANIMAL_WORDS ("Wemark Dairy" -> cattle);
      4. the site's name, by ANIMAL_WORDS ("Iowa Select - Union Sow" -> swine).
    A statement that names one animal beside a party name that names another: the statement decides (it describes the
    waste released; a party's name describes the business). texts is optional, so a call with three arguments reads
    the material and the names only. The basis names the source and quotes its words: 'the material: "Manure"',
    'the incident statement: "swine manure"', 'a staff note: "hog confinement"'."""
    material_found = [a for a, rx in ANIMAL_WORDS.items() if material and rx.search(material)]
    if material_found:
        return ("mixed" if len(material_found) > 1 else material_found[0]), f'the material: "{material}"'
    for i, text in enumerate(texts or []):
        found = animal_phrases(text)
        if found:
            animals = list(dict.fromkeys(a for a, _ in found))
            quoted = ", ".join(f'"{w}"' for w in dict.fromkeys(w for _, w in found))
            label = "the incident statement" if i == 0 else "a staff note"
            return ("mixed" if len(animals) > 1 else animals[0]), f"{label}: {quoted}"
    for label, text in (("the responsible party", party), ("the site's name", facility)):
        if not text:
            continue
        found = [a for a, rx in ANIMAL_WORDS.items() if rx.search(text)]
        if found:
            return ("mixed" if len(found) > 1 else found[0]), f'{label}: "{text}"'
    return "not stated", None


# ---------------------------------------------------------------- the listing

def form_token(page: str) -> str:
    m = re.search(r'name="__RequestVerificationToken"[^>]*\bvalue="([^"]+)"', page or "") or \
        re.search(r'value="([^"]+)"[^>]*name="__RequestVerificationToken"', page or "")
    if not m:
        raise ValueError("the spill search page carries no request token")
    return m.group(1)


def search_body(material_id: str, since: str | None) -> dict:
    body = {"MaterialId": material_id, "Status": "", "TransferredToCS": "false", "IsTransportation": "false",
            "IsFishKill": "false", "IsContinuesRelease": "false"}
    if since:
        body["ReceivedDateStart"] = since
    return body


def _cell(td: str) -> list[str]:
    return [F._clean(x) for x in re.split(r"<br\s*/?>", td) if F._clean(x)]


def parse_listing(page: str) -> list[dict]:
    """The rows of a spill search answer; ValueError when it is not one: no results table, other columns, no table body,
    a table not closed (its head, its body and the table itself), or a spill link the rows do not account for (tags may
    carry attributes)."""
    if not re.search(r'\bid\s*=\s*"ResultsTable"', page or ""):
        raise ValueError("not a spill search answer (no results table)")
    head = re.search(r"<thead\b[^>]*>(.*?)</thead>", page, re.S | re.I)
    cols = [F._clean(x) for x in re.findall(r"<th\b[^>]*>(.*?)</th>", head.group(1) if head else "", re.S | re.I)]
    if cols != LIST_HEADER:
        raise ValueError(f"the spill search answer's columns changed: {cols}")
    tb = re.search(r"<tbody\b[^>]*>", page, re.I)
    if not tb:
        raise ValueError("the spill search answer has no table body")
    end = re.search(r"</tbody\s*>\s*</table\s*>", page[tb.end():], re.I)
    if not end or not re.search(r"</thead\s*>", page[:tb.start()], re.I):
        raise ValueError("the spill search answer's table is not complete (a cut answer)")
    body = page[tb.end():tb.end() + end.start()]
    rows = []
    for tr in re.findall(r"<tr\b.*?</tr>", body, re.S | re.I):
        tds = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)
        href = re.search(r'href="([^"]*staffActionId=(\d+)[^"]*)"', tr, re.I)
        if len(tds) != len(LIST_HEADER) or not href:
            raise ValueError("a spill search row the reader cannot read")
        fac = re.search(r"stFacID=(\d+)", html.unescape(href.group(1)), re.I)
        c = [_cell(td) for td in tds]
        one = lambda i: c[i][0] if c[i] else None  # noqa: E731
        rows.append({"sid": href.group(2), "fac": fac.group(1) if fac else None, "spill_number": one(1),
                     "location": one(2), "county": one(3), "responsible_party": one(4), "staff": one(5),
                     "received": F._us_date(one(6) or ""), "status": one(7),
                     "completed": F._us_date(one(8) or ""), "materials": c[9], "quantities": c[10]})
    links = set(re.findall(r"staffActionId=(\d+)", page, re.I))
    if links != {r["sid"] for r in rows}:
        raise ValueError(f"the spill search answer links {len(links)} spills and the reader read {len(rows)} rows")
    return rows


# ---------------------------------------------------------------- a spill's page

def _esc(name: str) -> str:
    return re.escape(name)


def _in(seg: str, name: str) -> str | None:
    return F._input(seg, _esc(name))


def _sel(seg: str, name: str) -> str | None:
    return F._selected(seg, _esc(name))


def _box(seg: str, name: str) -> bool:
    return F._checked(seg, _esc(name))


def _ta(seg: str, name: str) -> str:
    return F._textarea(seg, _esc(name))


def readable(seg: str, name: str) -> bool:
    """Whether the control named name is on the page in its expected form: an input with its value attribute (DNR's
    form writes value="" for an empty field), a select with its options, or a textarea with its closing tag."""
    n = _esc(name)
    tag = re.search(rf'<input\b[^>]*\bname="{n}"[^>]*>', seg)
    if tag:
        return bool(re.search(r'(?<![\w-])value="[^"]*"', tag.group(0)))
    sel = re.search(rf'<select\b[^>]*\bname="{n}"[^>]*>(.*?)</select>', seg, re.S)
    if sel:
        return "<option" in sel.group(1)
    return bool(re.search(rf'<textarea\b[^>]*\bname="{n}"[^>]*>.*?</textarea>', seg, re.S))


def check_form(seg: str) -> None:
    missing = [n for n in REQUIRED_INPUTS + REQUIRED_SELECTS + REQUIRED_TEXTAREAS if not readable(seg, n)]
    if missing:
        raise ValueError(f"the spill form lacks {', '.join(missing)}: a partial read, the earlier fields are kept")


# every material line and every staff note must carry these controls; a row that lacks one (a renamed or dropped
# control) is a failed read that keeps the saved fields, never a line or a note silently left out
MATERIAL_CONTROLS = ("MaterialName", "materialID", "MediumTypeID", "Quantity", "UnitTypeID", "IsActive")
NOTE_CONTROLS = ("Note", "NoteDate")


def check_rows(seg: str, prefix: str, controls: tuple[str, ...]) -> None:
    """ValueError unless each row index of prefix[n].* on the page carries every control in its expected form
    (readable), and the indexes run 0..n-1."""
    found: dict[int, set] = {}
    for m in re.finditer(rf'\bname="{prefix}\[(\d+)\]\.(\w+)"', seg):
        found.setdefault(int(m.group(1)), set()).add(m.group(2))
    if sorted(found) != list(range(len(found))):
        raise ValueError(f"the spill form's {prefix} rows are not numbered 0..n: a partial read")
    for i, names in found.items():
        lack = [c for c in controls if c not in names or not readable(seg, f"{prefix}[{i}].{c}")]
        if lack:
            raise ValueError(f"the spill form's {prefix}[{i}] lacks {', '.join(lack)}: a partial read, the earlier "
                             "fields are kept")
    if prefix == "ActionComments" and re.search(r"ActionComments\[", seg) and not found:
        raise ValueError("the spill form's staff notes cannot be read: a partial read, the earlier fields are kept")


def _num(v: str | None) -> float | None:
    return float(v) if v not in (None, "") and re.fullmatch(r"-?\d+(?:\.\d+)?", v.strip()) else None


# the site header's mark beside the site's name and address: the field office ("FO 2"), or "Out of State" for a site
# outside Iowa ("Double H Ag Services - 434468821, 11628 320th Ave Coalville, MN", Out of State [219712])
SITE_MARK = re.compile(r'class="[^"]*\bcard-title\b[^"]*\btext-end\b[^"]*"[^>]*>\s*<h4\b[^>]*>(.*?)</h4>',
                       re.S | re.I)


def site_fields(site: str) -> dict:
    """The site block's fields as the page gives them: name, address, city, county, the state (the StateID select:
    "MN" for a Minnesota hauler's site, whose city and county the form may still hold from Iowa's lists) and
    out_of_state True when the site header prints "Out of State" (absent otherwise)."""
    out = {"name": _in(site, "Name") or None, "address": _in(site, "Address") or None,
           "city": _sel(site, "CityID"), "county": _sel(site, "CountyID"), "state": _sel(site, "StateID")}
    mark = SITE_MARK.search(site)
    if mark and F._clean(mark.group(1)).lower() == "out of state":
        out["out_of_state"] = True
    return out


def parse_spill(page: str) -> dict:
    """A spill page's fields as the field office entered them; ValueError when the page is not a spill record or its
    form is incomplete. The site block (the facility the spill is tied to) precedes the spill's own form."""
    i = (page or "").find('name="SpillID"')
    if i < 0:
        raise ValueError("not a FOCOMP spill page")
    i = page.rfind("<input", 0, i)
    site, seg = page[:i], page[i:]
    check_form(seg)
    check_rows(seg, "Materials", MATERIAL_CONTROLS)
    check_rows(seg, "ActionComments", NOTE_CONTROLS)
    mats, k = [], 0
    while _in(seg, f"Materials[{k}].MaterialName") is not None:
        p = f"Materials[{k}]."
        mats.append({"name": _in(seg, p + "MaterialName") or None, "material_id": _in(seg, p + "materialID") or None,
                     "medium": _sel(seg, p + "MediumTypeID"), "quantity": _in(seg, p + "Quantity") or None,
                     "unit": _sel(seg, p + "UnitTypeID"), "active": _box(seg, p + "IsActive")})
        k += 1
    notes, k = [], 0
    while _in(seg, f"ActionComments[{k}].Note") is not None:
        p = f"ActionComments[{k}]."
        notes.append({"date": _in(seg, p + "NoteDate") or None, "note": _in(seg, p + "Note") or None,
                      "sender": _in(seg, p + "NoteSender") or None})
        k += 1
    person = lambda pre: " ".join(x for x in (_in(seg, pre + "FirstName"), _in(seg, pre + "LastName")) if x) or None  # noqa: E731
    return {
        "spill_id": _in(seg, "SpillID"), "spill_number": _in(seg, "SpillNumber"),
        "staff_action_id": _in(seg, "StaffActionID"), "st_fac_id": _in(seg, "StFacID") or None,
        "site": site_fields(site) if _in(site, "StFacID") else None,
        "site_mark": (F._clean(mark.group(1)) or None) if (mark := SITE_MARK.search(site)) else None,
        "location": {"address": _in(seg, "SpillLocation.Address") or None,
                     "township": _in(seg, "SpillLocation.TownshipName") or None,
                     "zip": _in(seg, "SpillLocation.Zip") or None,
                     "section": _in(seg, "SpillLocation.Sec") or None, "tier": _in(seg, "SpillLocation.Tier") or None,
                     "range": _in(seg, "SpillLocation.Range") or None,
                     "range_dir": _in(seg, "SpillLocation.RangeDir") or None,
                     "huc12": _in(seg, "SpillLocation.HucCode") or None},
        "lat": _num(_in(seg, "SpillLocation.Latitude")), "lon": _num(_in(seg, "SpillLocation.Longitude")),
        "received_date": _in(seg, "ReceivedDate"), "received_time": _in(seg, "ReceivedTime"),
        "discovered_date": _in(seg, "DiscoveredDate"), "discovered_time": _in(seg, "DiscoveredTime"),
        "received_by": _sel(seg, "ReceivedByStaffId"), "assigned_to": _sel(seg, "AssignedToStaffId"),
        "anonymous": _box(seg, "IsAnonymous"), "dnr_observer": _box(seg, "IsDNRObserver"),
        "reporter": {"individual": _box(seg, "ReporterContact.IsIndividual"),
                     "company": _in(seg, "ReporterContact.Company") or None, "name": person("ReporterContact."),
                     "title": _in(seg, "ReporterContact.Title") or None,
                     "phone": _in(seg, "ReporterContact.PhoneNumber") or None,
                     "phone_ext": _in(seg, "ReporterContact.PhoneExt") or None,
                     "email": _in(seg, "ReporterContact.Email") or None},
        "responsible": {"unknown": _box(seg, "IsUnknown"), "individual": _box(seg, "IndividualIsResponsible"),
                        "company": _in(seg, "ResponsibleOrg.Company") or None,
                        "address": _in(seg, "ResponsibleOrg.Address") or None,
                        "city": _in(seg, "ResponsibleOrg.City") or None,
                        "state": _sel(seg, "ResponsibleOrg.StateId"),
                        "zip": (_in(seg, "ResponsibleOrg.ZipCode") or "").strip() or None,
                        "phone": _in(seg, "ResponsibleOrg.PhoneNumber") or None,
                        "email": _in(seg, "ResponsibleOrg.Email") or None,
                        "contact": person("ResponsibleContact."),
                        "contact_title": _in(seg, "ResponsibleContact.Title") or None,
                        "contact_phone": _in(seg, "ResponsibleContact.PhoneNumber") or None,
                        "contact_email": _in(seg, "ResponsibleContact.Email") or None},
        "statement": _ta(seg, "IncidentStatement") or None,
        "materials": mats,
        "transportation": _box(seg, "IsTransportation"), "fish_kill": _box(seg, "IsFishKill"),
        "continuing": _box(seg, "IsContinuesRelease"),
        "staff_action_date": _in(seg, "StaffActionDate") or None, "investigated": _sel(seg, "Investigated"),
        "closed": _sel(seg, "IsClosed"), "action_taken": _sel(seg, "ActionTakenID"),
        "report_not_expected": _box(seg, "ReportIsNotExpected"), "transferred_to_cs": _box(seg, "TransferredToCS"),
        "notes": notes,
    }


def check_against(fields: dict, prev: dict | None) -> None:
    """ValueError when a read carries a date or clock it cannot read, or a re-read would lose a readable one, its
    manure or poultry litter line, staff notes, the incident statement or the site block the earlier read had."""
    if prev and (prev.get("statement") or "").strip() and not (fields.get("statement") or "").strip():
        raise ValueError("the re-read has no incident statement where the earlier read had one: the earlier fields "
                         "are kept")
    if prev and prev.get("site") and not fields.get("site"):
        raise ValueError("the re-read has no site where the earlier read had one: the earlier fields are kept")
    if prev and farm_lines(prev.get("materials") or []) and not farm_lines(fields.get("materials") or []):
        raise ValueError("the re-read has no manure or poultry litter line where the earlier read had one: the earlier "
                         "fields are kept")
    if prev and len(fields.get("notes") or []) < len(prev.get("notes") or []):
        raise ValueError("the re-read has fewer staff notes than the earlier read: the earlier fields are kept")
    for d, t in (("received_date", "received_time"), ("discovered_date", "discovered_time")):
        new = fields.get(d)
        if new and not F._us_date(new):
            raise ValueError(f"unreadable {d}: a malformed read, the earlier fields are kept")
        if prev and F._us_date(prev.get(d) or "") and not F._us_date(new or ""):
            raise ValueError(f"{d} emptied where the earlier read had one: the earlier fields are kept")
        clock = (fields.get(t) or "").strip()
        if clock and not F._clock(clock):
            raise ValueError(f"unreadable {t}: a malformed read, the earlier fields are kept")
        if prev and F._clock(prev.get(t)) and not clock:
            raise ValueError(f"{t} emptied where the earlier read had one: the earlier fields are kept")


SITE_CONTROLS = {"name": "Name", "address": "Address", "city": "CityID", "county": "CountyID", "state": "StateID"}


def keep_saved_site(fields: dict, prev: dict | None) -> None:
    """A re-read never loses the site's saved values: each site control (name, address, city, county, state) that
    comes back empty, missing or unreadable where the earlier read had a value keeps the earlier value, and an
    unreadable header mark (site_mark None) keeps the earlier out_of_state. Each kept value is listed with its reason
    in fields["kept_fields"]. A control that reads a new value is taken (a corrected city)."""
    old, new = (prev or {}).get("site") or {}, fields.get("site")
    if not old or not new:
        return
    kept = {}
    for key, control in SITE_CONTROLS.items():
        if old.get(key) and not new.get(key):
            new[key] = old[key]
            kept[f"site.{key}"] = (f"the re-read's {control} control was empty, missing or unreadable: the earlier "
                                   "read's value is kept")
    if old.get("out_of_state") and not new.get("out_of_state") and not fields.get("site_mark"):
        new["out_of_state"] = True
        kept["site.out_of_state"] = "the re-read's site header mark could not be read: the earlier read's mark is kept"
    if kept:
        fields["kept_fields"] = kept


# ---------------------------------------------------------------- the record

def farm_lines(materials: list[dict]) -> list[dict]:
    """The lines the farm block describes: every active manure or poultry litter line, in the page's order."""
    return [m for m in materials if m.get("active", True) and (m.get("material_id") or "") in MATERIALS]


def _qty_words(qty: float, unit: str | None) -> str | None:
    words = UNIT_WORDS.get((unit or "").strip().lower())
    if not words:
        return None
    n = f"{qty:,.2f}".rstrip("0").rstrip(".")
    return f"{n} {words[0] if qty == 1 else words[1]}"


def make_record(f: dict, row: dict, at: str) -> dict | None:
    """The farm_release record of a spill's fields (f, parse_spill) and its listing row; None when no active line is
    manure or poultry litter."""
    lines = farm_lines(f["materials"])
    if not lines:
        return None
    mats = [dict(m, farm=any(m is x for x in lines)) for m in f["materials"]]
    texts = [f.get("statement") or ""] + [n.get("note") or "" for n in f.get("notes") or []]
    resp = f.get("responsible") or {}
    site = f.get("site") or {}
    log = log_account(texts, [resp.get("company"), resp.get("contact"), site.get("name")])
    account = log["words"] if log["case"] == "other" else None
    kind = "complaint" if account else "agency_record"
    # a report that came from someone else: the water is read on the field office's own words only, never on the
    # account as it came in nor on a medium coded on it
    others = log["case"] is not None
    w = water_reached([] if others else mats, log["texts"])
    start, sp = F.local_time(f["discovered_date"], f["discovered_time"])
    recd, _ = F.local_time(f["received_date"], f["received_time"])
    given = [(q, (m.get("unit") or "").strip(), m) for m in lines for q in [_num(m.get("quantity"))] if q and q > 0]
    units = {u.lower() for _, u, _ in given}
    # one unit on every farm line: their sum; lines in different units are listed, never added
    qty = sum(q for q, _, _ in given) if given and len(units) == 1 else None
    unit = given[0][1] if qty is not None else ""
    gal = qty if qty is not None and unit.lower() == "gal" else None
    volume_text = _qty_words(qty, unit) if qty is not None else \
        ("; ".join(w for w in (_qty_words(q, u) for q, u, _ in given) if w) or None)
    party = (resp.get("contact") if resp.get("individual") else resp.get("company")) or resp.get("company") or \
        resp.get("contact")
    facility = site.get("name")
    names = "; ".join(dict.fromkeys(m.get("name") for m in lines if m.get("name")))
    animal, basis = animal_of(names, party, facility, texts)
    farm = {"record_kind": kind, "material_as_written": names, "animal": animal,
            "water_reached": w["answer"], "fish_kill": bool(f.get("fish_kill"))}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    drain = drain_entered(log["texts"]) if w["answer"] != "no" else None
    if drain:
        farm["drain_entered_words"] = drain
    if given:
        farm["quantity_as_written"] = "; ".join(" ".join(x for x in (m.get("quantity"), u) if x) for _, u, m in given)
    if f.get("statement"):
        farm["cause_as_written"] = f["statement"]
    if facility:
        farm["facility_as_written"] = facility
    notes = [n for n in f.get("notes") or [] if n.get("note")]
    raw = {"spill_number": f.get("spill_number"), "spill_id": f.get("spill_id"), "st_fac_id": f.get("st_fac_id"),
           "county": f"{row['county']} County" if row.get("county") else None, "state": "IA",
           "location": f.get("location"), "site": f.get("site"),
           "point_basis": ("SpillLocation latitude and longitude as DNR entered them; the page does not say whether the "
                           "point is the spill's or the farm's"),
           "materials": [{k: v for k, v in m.items()} for m in f["materials"]],
           "narrative": f.get("statement"),
           "staff_notes": "\n".join(f"{n.get('date') or ''}: {n['note']}" for n in notes) or None,
           "notes_dated": f.get("notes") or [],
           "responsible_party": party, "responsible": resp, "reporter": f.get("reporter"),
           "anonymous": f.get("anonymous"), "dnr_observer": f.get("dnr_observer"),
           "received_by": f.get("received_by"), "assigned_to": f.get("assigned_to"),
           "transportation": f.get("transportation"), "continuing_release": f.get("continuing"),
           "fish_kill": f.get("fish_kill"), "closed": f.get("closed"), "completed_date": row.get("completed"),
           "action_taken": f.get("action_taken"), "investigated": f.get("investigated"),
           "staff_action_date": f.get("staff_action_date"),
           "time_zone": TZ_NAME, "timezone_note": "Central time: DNR's field office records are Iowa local times",
           "date_basis": ("Discovered date and time as the field office entered them; Received date and time is when "
                          "DNR received the report; the record gives no end of the release"),
           "_read_at": at}
    raw["record_kind_basis"] = (f'a third party\'s account with no finding of the field office: "{account}"' if account
                                else "the field office's spill record")
    if others and log["account"]:
        raw["report_as_received"] = " ".join(log["account"])
        raw["report_as_received_note"] = ("the report as it came to the field office; water reached is read on the "
                                          "field office's own words")
    if start:
        raw["started_basis"] = "discovered"         # the source's word for the time used as the start
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the report says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if row.get("unlisted_since"):
        raw["_unlisted_since"] = row["unlisted_since"]
    perr = None if start else "no Discovered date the reader can read"
    return event(source_id=SOURCE_ID, source_record_id=f.get("staff_action_id") or row["sid"],
                 event_type="farm_release", status="ongoing" if f.get("continuing") else "unknown",
                 waterbody_text=None if account else w.get("waterbody_text"), lat=f["lat"] or None, lon=f["lon"] or None,
                 coord_source="source" if f["lat"] else None, started_at=start, ended_at=None,
                 time_precision=sp, reported_at=recd, published_at=None, source_updated_at=None, fetched_at=at,
                 material="; ".join(m["name"] for m in f["materials"] if m.get("name") and m.get("active", True)),
                 volume_gal=gal, volume_text=volume_text,
                 estimate_flag="unknown", authority=AUTHORITY,
                 source_url=detail_url(row["sid"], f.get("st_fac_id") or row.get("fac")), raw=raw,
                 parse_error=perr, farm=farm)


def detail_url(sid: str, fac: str | None) -> str:
    return DETAIL_URL.format(sid=sid) + (f"&stFacID={fac}" if fac else "")


# ---------------------------------------------------------------- the queue and the budget

def note_failure(r: dict, at: str) -> None:
    """A read of spill r failed: its saved fields stay (the bypass reader's note_failure: backoff, and a spill read
    before is left out after MAX_READ_FAILURES). A spill never read that fails MAX_READ_FAILURES times is marked
    unread_failing: it is tried again only every SLOW_RETRY_H hours, last, and listed in meta.unread_failing."""
    F.note_failure(r, at)
    if not r.get("read_at") and int(r.get("failures") or 0) >= MAX_READ_FAILURES:
        r.pop("retry", None)
        r["unread_failing"] = at


def note_success(r: dict) -> None:
    F.note_success(r)
    for k in ("changed", "unread_failing"):
        r.pop(k, None)


def _days_before(day: str | None, at: str) -> float:
    if not day:
        return float("inf")
    a = datetime.fromisoformat(at.replace("Z", "+00:00")).date()
    return (a - datetime.fromisoformat(day).date()).days


def spills_to_read(state: dict, at: str, budget: int) -> list[str]:
    """[staffActionId], at most budget, from four queues: failed re-reads past their backoff (the longest waiting
    first; at most RETRY_SHARE of the budget), unread spills received in the last NEW_DAYS days (newest first), open
    or changed spills due a re-read (the longest unread first), and the backlog (kept at least BACKLOG_SHARE): spills
    saved under an older FIELDS_VERSION (the longest unread first), then the unread history from BACKFILL_FROM (newest
    first), then unread pages that keep failing (last, once a week). Slots a queue leaves unused go to the others in
    the same order."""
    retry, new, due, old, stale, slow = [], [], [], [], [], []
    for sid, r in (state.get("spills") or {}).items():
        if r.get("not_reread") and r.get("read_at"):
            continue
        received = (r.get("row") or {}).get("received") or ""
        if r.get("unread_failing"):
            if F._hours_since(r.get("failed_at"), at) >= SLOW_RETRY_H:
                slow.append((r.get("failed_at") or "", sid))
            continue
        if r.get("retry") or (r.get("failures") and not r.get("read_at")):
            if F._hours_since(r.get("failed_at"), at) < retry_wait_h(int(r.get("failures") or 1)):
                continue
            if r.get("read_at"):
                retry.append((r.get("failed_at") or "", sid))
                continue
        if not r.get("read_at"):
            if received and received < BACKFILL_FROM:
                continue
            (new if _days_before(received, at) <= NEW_DAYS else old).append((received, sid))
        elif r.get("changed") or (r.get("closed") != "Closed" and F._hours_since(r["read_at"], at) >= REREAD_H):
            due.append((r["read_at"], sid))
        elif r.get("fields") and (r.get("fields_version") or 1) < FIELDS_VERSION:
            stale.append((r["read_at"], sid))       # saved under an older FIELDS_VERSION: read once more
    retry.sort()
    new.sort(reverse=True)
    due.sort()
    old.sort(reverse=True)
    stale.sort()
    slow.sort()
    # the backlog: the spills saved under an older FIELDS_VERSION (the longest unread first), then the unread history
    # (newest first), then the unread pages that keep failing (tried again last, once a week)
    old = stale + old + slow
    budget = max(budget, 0)
    retry_cap = max(1, int(budget * RETRY_SHARE)) if budget else 0
    backlog_min = min(len(old), max(1, int(budget * BACKLOG_SHARE)) if budget >= 2 else 0)
    take_retry = retry[:retry_cap]
    fresh = new + due
    take_fresh = fresh[:max(budget - len(take_retry) - backlog_min, 0)]
    take_old = old[:max(budget - len(take_retry) - len(take_fresh), 0)]
    room = budget - len(take_retry) - len(take_fresh) - len(take_old)
    extra_retry = retry[len(take_retry):][:max(room, 0)]
    room -= len(extra_retry)
    extra_fresh = fresh[len(take_fresh):][:max(room, 0)]
    picked = take_retry + extra_retry + take_fresh + extra_fresh + take_old
    return [sid for _, sid in picked][:budget]


def backlog_left(state: dict | None, at: str | None) -> bool:
    """Whether the backlog remains: a spill received from BACKFILL_FROM and more than NEW_DAYS days before `at` that
    has never been read (an unread page that keeps failing aside), or a spill saved under an older FIELDS_VERSION."""
    for r in ((state or {}).get("spills") or {}).values():
        if r.get("unread_failing") or (r.get("not_reread") and r.get("read_at")):
            continue
        received = (r.get("row") or {}).get("received") or ""
        if not r.get("read_at"):
            if (not received or received >= BACKFILL_FROM) and (at is None or _days_before(received, at) > NEW_DAYS):
                return True
        elif r.get("fields") and (r.get("fields_version") or 1) < FIELDS_VERSION:
            return True
    return False


def page_budget(state: dict | None = None, at: str | None = None) -> int:
    """Spill pages this run: HISTORY_BUDGET while the backlog remains (backlog_left), else PAGE_BUDGET, whatever the
    queue holds. New and open spills come first either way (spills_to_read)."""
    return HISTORY_BUDGET if backlog_left(state, at) else PAGE_BUDGET


def check_listing_size(state: dict, rows: list[dict], since_day: str | None, materials: set) -> None:
    """ValueError when a listing holds fewer than half the spills already saved for the same search (the same
    materials, received on or after since_day): a short answer is a failed read, never a reason to mark saved spills
    unlisted."""
    saved = [r for r in (state.get("spills") or {}).values()
             if set((r.get("row") or {}).get("material_ids") or []) & materials
             and (not since_day or ((r.get("row") or {}).get("received") or "") >= since_day)]
    if saved and len(rows) * 2 < len(saved):
        raise ValueError(f"the spill search answer lists {len(rows)} spills where {len(saved)} are saved for the same "
                         "search: a short answer, the saved spills stay")


def fold_listing(state: dict, rows: list[dict], at: str, whole: bool) -> int:
    """Merge a listing's rows into state: a new spill is queued, a changed row marks a read spill for a re-read, and
    with a whole listing a spill no longer shown is marked unlisted. Returns the new spills."""
    spills = state.setdefault("spills", {})
    added, seen = 0, set()
    for row in rows:
        seen.add(row["sid"])
        cur = spills.get(row["sid"])
        if cur is None:
            spills[row["sid"]] = {"row": row, "listed_at": at}
            added += 1
            continue
        old = cur.get("row") or {}
        keys = ("status", "completed", "materials", "quantities")
        if cur.get("read_at") and any(old.get(k) != row.get(k) for k in keys):
            cur["changed"] = True
        if old.get("material_ids"):
            row = dict(row, material_ids=sorted(set(old["material_ids"]) | set(row.get("material_ids") or [])))
        cur["row"] = row
        cur["listed_at"] = at
        cur.pop("unlisted_since", None)
    if whole:
        for sid, r in spills.items():
            if sid not in seen and not r.get("unlisted_since"):
                r["unlisted_since"] = at
    return added


def records(state: dict) -> tuple[list[dict], int]:
    out, not_farm = [], 0
    for sid, r in sorted((state.get("spills") or {}).items(), key=lambda kv: int(kv[0])):
        f = r.get("fields")
        if not f:
            continue
        rec = make_record(f, dict(r.get("row") or {"sid": sid}, unlisted_since=r.get("unlisted_since")),
                          r.get("read_at"))
        if rec is None:
            not_farm += 1
            continue
        out.append(rec)
    return out, not_farm


# ---------------------------------------------------------------- the network

def get_page(url: str, counter=None) -> str:
    """A spill page by the shared transport (the bypass reader's getter's, common.http_get), counted: one request is
    taken before it is sent and the transport takes one for each further request (a proxy tier, a redirect hop)."""
    time.sleep(PAUSE_S)
    if counter is not None:
        counter.take()
    r = http_get(url, get=requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    return r.text


def post(sess, url: str, data: dict, headers: dict, counter) -> requests.Response:
    """A listing POST, its redirects followed here so that each hop is counted as a request before it is sent (a
    failed hop included): 307 and 308 post again, others get; more than MAX_REDIRECTS hops is a failed read."""
    counter.take()
    a = sess.post(url, data=data, timeout=(20, 300), headers=headers, allow_redirects=False)
    for _ in range(MAX_REDIRECTS):
        if not a.is_redirect:
            break
        url = urljoin(a.url or url, a.headers["location"])
        counter.take()
        if a.status_code in (307, 308):
            a = sess.post(url, data=data, timeout=(20, 300), headers=headers, allow_redirects=False)
        else:
            a = sess.get(url, timeout=(20, 300), headers=headers, allow_redirects=False)
    if a.is_redirect:
        raise requests.TooManyRedirects(f"the spill search answered with more than {MAX_REDIRECTS} redirects")
    a.raise_for_status()
    return a


def listing(sess, materials: list[str], since: str | None, counter=None) -> tuple[list[dict], int]:
    """The rows of the spill search for each material (one GET for the token, one POST per material) and the requests
    attempted (a failed one and each redirect hop included). A row listed under both materials is one row."""
    counter = counter or Requests(None)
    counter.take()
    r = http_get(SEARCH_PAGE, get=sess.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    token = form_token(r.text)
    rows = {}
    for mid in materials:
        time.sleep(PAUSE_S)
        a = post(sess, SEARCH_POST, search_body(mid, since), {**HEADERS, "XSRF-TOKEN": token,
                                                               "X-Requested-With": "XMLHttpRequest",
                                                               "Referer": SEARCH_PAGE}, counter)
        for row in parse_listing(a.text):
            cur = rows.setdefault(row["sid"], dict(row, material_ids=[]))
            cur["material_ids"] = sorted(set(cur["material_ids"]) | {mid})
    return list(rows.values()), counter.made


def _files(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("=")
            out[k] = Path(v).read_text(encoding="utf-8")
    return out


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    since = _arg(argv, "--since")
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_path = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    list_files, spill_files = _files(argv, "--listing-file"), _files(argv, "--spill-file")
    offline = bool(list_files or spill_files)
    state = read_json(state_path, {}) or {}
    t0 = time.monotonic()
    errors, counter = [], Requests(None)
    last_full = (state.get("listing") or {}).get("full_at")
    whole = not since and F._hours_since(last_full, at) >= FULL_LIST_H
    ask_since = since or (None if whole else
                          (datetime.fromisoformat(at.replace("Z", "+00:00")) - timedelta(days=RECENT_DAYS))
                          .strftime("%m/%d/%Y"))
    rows, listed_ok = [], False
    try:
        if offline:
            for mid, text in list_files.items():
                for row in parse_listing(text):
                    row["material_ids"] = [mid]
                    rows.append(row)
            whole = whole and set(list_files) >= set(MATERIALS)
        else:
            rows, _ = listing(session or requests.Session(), list(MATERIALS), ask_since, counter)
        if since:
            rows = [r for r in rows if (r.get("received") or "") >= (F._us_date(since) or "")]
        check_listing_size(state, rows, None if whole else F._us_date(ask_since),
                           set(list_files) if offline else set(MATERIALS))
        listed_ok = True
    except (requests.RequestException, ValueError) as e:
        errors.append(f"listing: {error_text(e)}")
        rows = []
    added = fold_listing(state, rows, at, whole) if listed_ok else 0
    if listed_ok:
        state.setdefault("listing", {})["full_at" if whole else "short_at"] = at
    budget_arg = _arg(argv, "--budget")
    cap = page_budget(state, at)
    budget = min(int(budget_arg), cap) if budget_arg else cap
    if offline:
        todo = [sid for sid in spill_files if sid in state.get("spills", {})]
    else:
        todo = spills_to_read(state, at, budget)
        if since:
            todo = [s for s in todo if ((state["spills"][s].get("row") or {}).get("received") or "")
                    >= (F._us_date(since) or "")]
    read, saved, failed = 0, [], 0
    for sid in todo:
        if not offline and time.monotonic() - t0 > WALL_S:
            errors.append(f"spill {sid}: not read this run (time limit), queued")
            break
        r = state["spills"][sid]
        try:
            page = spill_files[sid] if offline else get_page(detail_url(sid, (r.get("row") or {}).get("fac")), counter)
            fields = parse_spill(page)
            if fields.get("staff_action_id") not in (None, "", sid):
                raise ValueError(f"the page is spill {fields.get('staff_action_id')}, not {sid}")
            check_against(fields, r.get("fields"))
            keep_saved_site(fields, r.get("fields"))
            r.update(fields=fields, read_at=at, closed=fields["closed"], fields_version=FIELDS_VERSION)
            note_success(r)
            saved.append({"staff_action_id": sid, **fields})
            read += 1
        except (requests.RequestException, ValueError) as e:
            note_failure(r, at)
            failed += 1
            errors.append(f"spill {sid}: {error_text(e)}")
    for sid, r in sorted((state.get("spills") or {}).items()):
        # a failed re-read waiting for its retry, or a page never read that keeps failing (tried once a week): the
        # feed's health stays marked until the page is read
        if (r.get("retry") or r.get("unread_failing")) and not any(e.startswith(f"spill {sid}:") for e in errors):
            errors.append(f"spill {sid}: an earlier read failed and it has not been read again yet")
    if saved and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "spills": saved}, indent=1))
    write_json(state_path, state)
    recs, not_farm = records(state)
    spills = state.get("spills") or {}
    unread = sum(1 for r in spills.values() if not r.get("read_at"))
    meta = {"registry_ids": [SOURCE_ID], "url": SEARCH_PAGE, "materials": MATERIALS,
            "listing": "whole" if whole else ("saved answers" if offline else f"received from {ask_since}"),
            "listed_rows": len(rows),
            "new_spills": added, "spills_known": len(spills), "spills_unread": unread, "pages_read": read,
            "page_budget": budget, "requests": counter.made,
            "pages_failed": failed, "listing_failed": not listed_ok,
            "unread_failing": sorted(sid for sid, r in spills.items() if r.get("unread_failing")),
            "not_animal_waste": not_farm, "backfill_from": BACKFILL_FROM, "errors": errors[:20],
            "not_reread": sorted(sid for sid, r in spills.items() if r.get("not_reread")),
            "cadence": f"the spill search each run; {budget} spill pages a run, new and open spills first"}
    ok = listed_ok or read > 0
    if not ok:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]), meta=meta, path=out_path)
        print(f"{SOURCE_ID}: FAILED {errors[:3]}", file=sys.stderr)
        return 1
    if errors:
        meta["unread"] = errors[:50]
        path = write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta,
                            path=out_path)
        print(f"{SOURCE_ID}: {len(rows)} listed, {read} spill pages read; {len(errors)} unread; {len(recs)} records "
              f"-> {path}")
        return 0
    path = write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: {len(rows)} listed ({added} new), {read} spill pages read, {unread} unread; {len(recs)} "
          f"records -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
