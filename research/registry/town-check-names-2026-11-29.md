# Generic and shared water names: the town check (2026-11-29)

On 2026-11-28 a City of Gloucester report naming "Inner harbor (SSO 009)" was placed on Boston Inner Harbor: the
status resolver matched the bare alias "Inner Harbor" with no check against the reporting town, and the report had no
point. That case was fixed the same day (`pipeline/tests/test_ma_inner_harbor.py`). This note covers the rest of that
class of names.

## The rule

A report with no point is placed on a water by a generic or shared name only where something in the report agrees with
that record's place: the report's or the discharger's town among the record's towns, or, in a state where the
resolver reads counties (`COUNTY_STATES`), the county the report gives is one the record reaches. When nothing agrees,
the report stays unplaced (the note says which name and which records). A report with a point is judged by its point,
as before. Registry outfalls and the ingesters' own placements (the MassDEP crosswalk's town rows) come before the name
step and are unchanged.

Where: `pipeline/build/status.py`, `Resolver.by_name` (the step after the county check), with
`Resolver.needs_place_tie` and `Resolver.place_ties`. The names covered:

- **Bare branch names** (`GENERIC_BRANCH`): "North Branch", "W Branch", "South Fork", "Middle Prong" and the like, with
  or without a trailing kind word ("North Branch River"). With a kind word, only where it is not the record's own name:
  West Virginia's West Fork River, Missouri's and Arkansas's North Fork River and West Virginia's Middle Fork River are
  proper names and are placed as before. A record whose own name is a bare branch name (`east-branch-ma`,
  `north-fork-wv` and others) is covered: "East Branch" alone does not say which.
- **Massachusetts "Town River" and "West River"** (`PLACE_TIE_NAMES`): `town-river-ma` is the Town River of West
  Bridgewater and Bridgewater, and Quincy's Town River (Town River Bay) has no record; `west-river-ma` is Upton's West
  River, a name many New England waters carry.

The MassDEP crosswalk (`data/reference/ma-portal-waterbody-crosswalk.csv`) had unscoped rows `TOWN RIVER` and
`WEST RIVER` that placed the name in any town before the status resolver saw it. They are now no-slug rows with town
rows: `TOWN RIVER@BRIDGEWATER`, `TOWN RIVER@WEST BRIDGEWATER`, `WEST RIVER@UPTON` (the record's own towns).

## The aliases found

Whole-text aliases that are a bare branch name, across every waters file the resolver loads (the state extracts,
`waters-extra.json`, `waters-nhd.json`, `water-aliases.json`): 20 names on 28 records.

| State | Alias | Records |
|---|---|---|
| CA | middle fork | middle-fork-feather-river-ca |
| IL | north fork | north-fork-east-fork-kaskaskia-river-il |
| KS | n branch | north-branch-hickory-creek-ks |
| KS | s branch | south-branch-little-walnut-river-ks |
| KS | w branch | west-branch-gypsum-creek-ks, west-branch-whitewater-river-ks |
| MD | west branch | west-branch-herbert-run-md |
| MN | east branch | east-branch-flandreau-creek-mn |
| MN | east fork | east-fork-beaver-creek-mn |
| MN | north branch | north-branch-sunrise-river-mn, north-branch-two-rivers-mn |
| MN | south branch | south-branch-two-rivers-lake-bronson-mn, south-branch-wild-rice-river-mn, south-branch-yellow-medicine-river-mn |
| MN | south fork | south-fork-crooked-creek-mn, south-fork-watonwan-river-mn, south-fork-whitewater-river-mn |
| MN | west branch | west-branch-rum-river-mn, west-branch-twelvemile-creek-mn |
| OH | west fork | west-fork-mill-creek-cincinnati-oh, west-fork-mill-creek-oh |
| SD | west fork | west-fork-vermillion-river-sd |
| VA | east branch | east-branch-jackson-river-va |
| VT | north branch | north-branch-winooski-river-vt |
| WV | north fork | north-fork-hughes-river-wv |
| WV | south fork | south-fork-south-branch-potomac-river-wv |
| WV | west fork | west-fork-little-kanawha-river-wv |
| WY | north fork | north-fork-little-muddy-creek-wy |

Three-word aliases of the same shape sit in the name index and are covered too: "north branch river"
(`north-branch-winooski-river-vt`). The aliases were guarded, not removed: each still places a report from its record's
towns, which is how the live ones are used.

Not changed: `mill-river-stamford-ct` carries the alias "mill river", but Connecticut has three Mill River records by
name, so a bare "Mill River" already goes only to the one whose towns hold the report's town, or stays unplaced. The
same holds for Kansas's "mill creek" alias on `south-fork-mill-creek-ks` (four other Mill Creek records).

## Measured on the saved pipeline state

Input: the pipeline state saved 2026-11-28 (329,813 reports loaded). Every report was resolved twice, once with the
status resolver on main and once with this branch's, and the two placements compared (water records, how matched, waters
named but not placed, and no-receiving-water findings). This covers every caller of the name step, not only the main
one: the outfall-group and operator steps of the registry fallback, negation, the registry pass, the note on waters a
report names, and the ingest-side CIWQS placement.

- All 109,811 reports with no point: **0 differences**.
- All 329,813 reports, with and without a point: **0 differences**.

A first pass resolved only the 6,391 no-point reports whose text holds one of the names; it missed the other callers
(an outfall group's name, a negated clause, a county list), which the review of 2026-11-29 found. The full comparison
above replaces it. The names that place reports today, all unchanged:

| Name (state) | Placed by the name before | Stay | Moved | Unplaced |
|---|---|---|---|---|
| "North Branch" (VT, Montpelier) | 7 | 7 | 0 | 0 |
| "North Branch River" (VT, Montpelier) | 2 | 2 | 0 | 0 |
| "West Branch" (MD, Catonsville) | 1 | 1 | 0 | 0 |
| "Unnamed tributary of the West River" (MA, Upton) | 1 | 1 | 0 | 0 |
| "Town River" (MA) | 0 | 0 | 0 | 0 |
| every other branch alias above | 0 | 0 | 0 | 0 |
| **All 329,813 reports** | | **329,813 unchanged** | **0** | **0** |

The four placements that stay are right: Montpelier is on the North Branch of the Winooski, Catonsville on the West
Branch of Herbert Run, and the Upton report names a tributary of Upton's West River. No report moved or lost its
water, so there were no moved or unplaced samples to read; the change closes the gap before a report falls into it.
Reports placed by a registry outfall with the same words ("North Branch" or "North Branch River" at Montpelier's
outfalls, 162 reports; "West Fork" at Cincinnati's, 2) are placed before the name step and are untouched. Reports
already unplaced stay so: "Middle Prong" (NC, 2), "Middle Branch" (SC, 2; MD, 1), "North Branch" (CT, 1), "East Branch" (VT, 1).

MassDEP crosswalk: of the 19,811 cached portal rows, none gives "Town River" or "West River" as its water body; one
(Upton) names "Unnamed tributary of the West River" in its description, which the crosswalk does not read and the
status resolver places on `west-river-ma` by Upton, as before.

## Which steps apply the check

The check sits in `Resolver.by_name` and is on by default; a caller turns it off with `tie=False` where it recognises a
name rather than places a report on it, or reads the operator's own listing:

| Caller | Check | Why |
|---|---|---|
| main name step (`_resolve`), waters also named (`_also_named_waters`), CIWQS placement | on | positive placement |
| registry fallback: the water an outfall group names ("North Branch CSOs: 009") | on | positive placement; the permit's registry outfalls and the discharger's towns are ties |
| registry pass: whether the report names another water (`registry_first`) | on | an untied generic name does not overrule the registry |
| registry row's receiving water (`row_water`) | on | the row's own point decides; the row's city and permit are ties |
| water named but not placed (`named_in`) | on | lists only waters the report ties to |
| negated clauses (`negated_waters`) | off | "did not reach Town River" must still take the Town River off (review P2-1) |
| operator's listed receiving waters (`by_registry`, data/dischargers.json) | off | the operator itself is the tie |
| whether the report named the river it is on (`report_named_rivers`) | off | recognition for a note |
| provisional outfall match (`provisional_outfalls.py`) | off | its own distance check decides |

The ties (`Resolver.place_ties`): a town of the report or its discharger among the record's towns; the county or
counties the report gives, read as the county step reads them (`report_county`: `raw.county`, and `raw.counties` for
Missouri's operators; review P2-2); or a registry outfall of the report's permit within the name-match distance of the
record (review P3).

One shape changes from main, and no report in the saved state has it: an outfall group named only "North Branch" with
no permit, town or point was placed on the North Branch Winooski; it now stays unplaced. With another operator's
permit (Bellows Falls' or Burlington's) main also put it on Montpelier's North Branch; it now falls to that permit's own
registry water.

## Left as they are

- **Gloucester Harbor's towns.** `gloucester-harbor-ma` lists "Freshwater Cove Village" and "Rocky Neck", not
  Gloucester. The record comes from the openboatlaunch extract (`waters-ma.json`, `waters-new-england.json`), whose
  builder rewrites `towns` on each extract; `water-aliases.json` and `water-state-parts.json` add aliases and state
  parts, not towns. There is no sanctioned way to add a town to an extract record, so it is left. Gloucester's own
  reports are placed by the crosswalk's town rows (`INNER HARBOR@GLOUCESTER`, `HARBOR COVE@GLOUCESTER`,
  `GLOUCESTER HARBOR`), which do not depend on the record's towns. The fix belongs upstream, in the openboatlaunch record.
- **Falmouth "Inner Harbor".** No Falmouth report is in the cached MassDEP portal rows (19,811) or in the saved
  reports, so no `INNER HARBOR@FALMOUTH` row was added. A bare "Inner Harbor" from Falmouth stays unplaced until a real
  report shows the wording.
- **West River's lower towns.** `west-river-ma` lists Upton only, though its line runs south toward Northbridge and
  Uxbridge. The crosswalk row follows the record's towns; a report from those towns that says only "West River" stays
  unplaced. None is in the cached rows.

Tests: `pipeline/tests/test_town_check_names.py` (each alias from a town no record of it lists, and with no town, is
unplaced; from its record's own town it is placed; the live Montpelier, Catonsville and Upton cases; Town River from
Quincy unplaced, from the Bridgewaters placed; the crosswalk rows; a county tie in Minnesota; a point still decides).
`pipeline/tests/test_resolver_names.py`: its "North Branch" case now gives the permit its town (Montpelier), and the
same text from a permit with no town is unplaced.
