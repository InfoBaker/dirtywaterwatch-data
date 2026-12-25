"""The farm permit set: the permits of EPA's ICIS-NPDES file that are animal feeding operations' permits.

One set for every reader of the file, so that the operations listed from EPA's permit file (us_epa_icis_cafo) and the
records a reader takes from EPA's other members for those operations (the violation file, NPDES_SE_VIOLATIONS) cover the
same permits. The set is decided from four members of the national download (us_epa_icis_cafo.ZIP_URL; field meanings
in its dictionary, us_epa_icis_cafo.DICTIONARY):
  NPDES_PERM_COMPONENTS.csv  the permit's components: COMPONENT_TYPE_CODE CAF ("CAFO"), SWC ("Storm Water
                             Construction"), SWI ("Storm Water Industrial"), and others not used here.
  NPDES_SICS.csv, NPDES_NAICS.csv
                             the permit's industry codes (SIC_CODE, NAICS_CODE), each with PRIMARY_INDICATOR_FLAG ("Y":
                             EPA's primary code for the permit), read twice: first the rows of the codes named here, then
                             the primary rows of any other code for the numbers the first pass found.
  ICIS_PERMITS.csv           the current version's (VERSION_NMBR 0) PERMIT_TYPE_CODE, MASTER_EXTERNAL_PERMIT_NMBR and
                             FACILITY_TYPE_INDICATOR, and the master general permits' own type and PERMIT_NAME.

The rules, in order (each permit number decided once; counts measured on the archive of Dec. 20, 2026):
  1. The CAF component: a candidate, whatever its codes or master (6,741 numbers).
  2. A coverage under a general permit for feeding operations: a candidate, whatever its own components and codes.
     A master general permit is for feeding operations when EPA's file names it so: it carries the CAF component and
     its PERMIT_NAME is blank, is its own number, or names animals or their operations (ANIMAL_WORDS); or it is one of
     the general permits in FARM_MASTERS, which EPA's file names as permits for feeding operations without giving
     them the component, or whose coverages it names and codes as farms (Mississippi's MSG200000). A master that carries the component under another name is not one: Maryland gives every
     component to each of its general permits ("Industrial Stormwater", "Swimming Pools", "Coal Mines").
  3. Any other permit with a livestock industry code (LIVESTOCK_SIC, LIVESTOCK_NAICS: SIC 0211-0219, 0241,
     0251-0259, 0272, 0291; NAICS 1121, 1122, 1123, 1124 and 112990) is decided by these, in order:
       a number in NOT_FARMS, a business EPA's file names as another kind (a meat packer, a racetrack, a market, a
         bakery, a filling station, a water plant, a laboratory animal breeder, a feed mill, a riding club) whatever
         its codes: out (NOT_A_FARM);
       a coverage under any other general permit (a GPC row with a master): out (COVERAGE_OTHER: construction and
         industrial stormwater, sanitary, dewatering and the like);
       a stormwater component (SWC, SWI): out (STORMWATER);
       a number of a construction stormwater series (CONSTRUCTION_SERIES: "PAD", Pennsylvania's individual permits
         for construction, EPA's file gives 1,387 of its 3,322 PAD permits the SWC component and no other component
         to any; "MSR10", Mississippi's construction series, 2,921 numbers, 2,899 of them coverages under the
         construction general permit MSR100000, and 54 of the 55 that carry a component carry SWC): out
         (CONSTRUCTION);
       a public sewage plant (FACILITY_TYPE_INDICATOR "POTW"): out (POTW);
       a fish or other aquatic animal code (SIC 0273, 0921; NAICS 1125): out (AQUATIC): fish hatcheries carry
         NAICS 112990 beside SIC 0921;
       hatchery codes alone (SIC 0254, NAICS 112340): out (HATCHERY): a hatchery is not a feeding operation;
       a primary code that is not a livestock code, and no livestock code as a primary code: out (NOT_PRIMARY): a
         poultry plant, a racetrack, a mine or a crop farm with a livestock code beside its own; a permit whose codes
         carry no primary flag at all is kept (EPA's file names no primary code for it);
       else a candidate.
     A livestock-coded number with no current version: out (NO_CURRENT).
  4. Every candidate is then classed by its type (permit_class): an NPDES permit (NPD "NPDES Individual Permit", GPC
     "General Permit Covered Facility") is a farm permit (NPDES), except a coverage under a "State Issued Master
     General Permit (Non-NPDES)" (SNN), which is a farm permit under state law (STATE); SIN "Individual State Issued
     Permit (Non-NPDES)" is a farm permit under state law too; UFT "Unpermitted Facility" is EPA's record of a farm
     without a permit (UNPERMITTED); master general permits (NGP, SNN) are the permits others are covered under
     (MASTER); IIU and APR are other records (OTHER). A type outside TYPE is the caller's failure to raise.

Measured (archive of Dec. 20, 2026, the rules above): 12,994 numbers decided; 9,930 NPDES farm permits (the CAF
component alone: 6,437), 849 farm records without a permit, 686 farm permits under state law (673 of them coverages
under New York's state-issued "ECL CAFO" permit). The listings take the NPDES class, each record said to hold a
federal discharge permit, and the UNPERMITTED class, each record marked as EPA's record of an operation without one
(us_epa_icis_cafo.UNPERMITTED_ID); a reader of EPA's other members takes the classes it can word. The listing also
withholds a number whose rows disagree and leaves out a permit outside the fifty states, the District of Columbia and
Puerto Rico (us_epa_icis_cafo.build), which classify cannot see: a reader that ties its
records to the listing ties them by the listing's own records.

How a reader uses it: read_codes (the two code members, twice each), read the components with keep_component (CAF
rows, and the stormwater rows of coded numbers), make a Selection, stream ICIS_PERMITS keeping Selection.keep_permit
rows (the candidates' rows, the coverages under masters that may be for feeding operations, and every master's row),
then Selection.decide(permits) for the candidates' verdicts and classify() for each candidate's class.
read_farm_permits does all of it with the operations transport (us_epa_icis_cafo.member_rows).
"""
from __future__ import annotations

import re

# PERMIT_TYPE_CODE in EPA's words (the dictionary, PERMIT_TYPE_DESC's valid values)
TYPE = {"NPD": "NPDES Individual Permit", "NGP": "NPDES Master General Permit",
        "GPC": "General Permit Covered Facility", "SNN": "State Issued Master General Permit (Non-NPDES)",
        "IIU": "Individual IU Permit (Non-NPDES)", "SIN": "Individual State Issued Permit (Non-NPDES)",
        "APR": "Associated Permit Record", "UFT": "Unpermitted Facility"}
MASTER_TYPES = ("NGP", "SNN")    # master general permits: others are covered under them; never an operation
FEDERAL = ("NPD", "GPC")         # an NPDES (federal discharge) permit, or coverage under one
STATE_MASTER = "SNN"             # "State Issued Master General Permit (Non-NPDES)": a coverage under it is state law's

CAFO = "CAF"
STORMWATER_COMPONENTS = ("SWC", "SWI")
COMPONENT_KEPT = (CAFO, *STORMWATER_COMPONENTS)
# SIC (1987 manual, Major Group 02 "Agricultural Production-Livestock and Animal Specialties"): 0211 beef cattle
# feedlots, 0212 beef cattle except feedlots, 0213 hogs, 0214 sheep and goats, 0219 general livestock, 0241 dairy farms,
# 0251 broiler, fryer and roaster chickens, 0252 chicken eggs, 0253 turkeys and turkey eggs, 0254 poultry hatcheries,
# 0259 poultry and eggs not elsewhere classified, 0272 horses and other equines, 0291 general farms, primarily livestock
LIVESTOCK_SIC = frozenset({"0211", "0212", "0213", "0214", "0219", "0241", "0251", "0252", "0253", "0254", "0259",
                           "0272", "0291"})
# NAICS: 1121 cattle ranching and farming, 1122 hog and pig farming, 1123 poultry and egg production, 1124 sheep and
# goat farming (by their four-digit industry group), and 112990 all other animal production
LIVESTOCK_NAICS_GROUPS = ("1121", "1122", "1123", "1124")
LIVESTOCK_NAICS_CODES = frozenset({"112990"})
HATCHERY_SIC, HATCHERY_NAICS = frozenset({"0254"}), frozenset({"112340"})   # poultry hatcheries
AQUATIC_SIC = frozenset({"0273", "0921"})   # animal aquaculture; fish hatcheries and preserves
AQUATIC_NAICS_GROUP = "1125"                # aquaculture
SIC_COLUMNS = ("NPDES_ID", "SIC_CODE", "PRIMARY_INDICATOR_FLAG")
NAICS_COLUMNS = ("NPDES_ID", "NAICS_CODE", "PRIMARY_INDICATOR_FLAG")
SICS, NAICS = "NPDES_SICS.csv", "NPDES_NAICS.csv"

KEY = re.compile(r"[A-Z]{2}[A-Z0-9]{7}")   # a permit number: two letters and seven letters or digits
# The general permits EPA's file names as permits for feeding operations without the CAF component (PERMIT_NAME on
# the archive of Dec. 20, 2026, in brackets): MIG010000 ("Gen Pmt-Large CAFO"), MIG019000 ("General Permit Large
# CAFO"), MIG440000 ("GP-Conc Animal Feeding Op"), GAG810000 ("SWINE FEEDING OPS (LESS THAN 1000)"), CAG018001
# ("Concentrated Animal Feeding Operations (Dairy and Related)"), CAG017001 ("Concentrated Animal Feeding Operations
# (CAFO - RB7)"), COA931000 ("CAFO PERMIT"), COA934000 ("Colorado General CAFO Permit"), COG930000 ("GENERAL PERMIT -
# COLO CAFO"), MSG220000 ("CAFO General Permt"), TNG440000 ("CAFO (obsolete, general)"); and MSG200000, an "NPDES
# Master General Permit" with no name and no component, whose 1,449 coverages EPA's file names and codes as poultry
# farms (1,380 with a farm word in the name; of the 1,447 coded, 1,141 with SIC 0251 and 301 with 0252 as the primary
# code; 1,445 terminated). A number here is a general permit for feeding operations by the file as it was measured.
FARM_MASTERS = frozenset({"MIG010000", "MIG019000", "MIG440000", "GAG810000", "CAG018001", "CAG017001", "COA931000",
                          "COA934000", "COG930000", "MSG220000", "TNG440000", "MSG200000"})
# Permits with a livestock code as their primary code that EPA's own names show are another kind of business (the
# FACILITY_NAME, or the PERMIT_NAME where the facility's is "UNKNOWN", on the archive of Dec. 20, 2026): meat packers
# NE0052361 (ROODE PACKING COMPANY INC), NM0021385 (SCHWARTZMAN PACKING CO), NM0021580 (KARLER PACKING CO); racetracks
# IL0063487 (ARLINGTON INTERNATL RACECOURSE), OH0142221 (BEULAH PARK), WA0031496 (EMERALD DOWNS, NAICS 711212
# "Racetracks" beside SIC 0272); Pennsylvania's general permit for petroleum-contaminated groundwater (PAG-05) held by
# PAG053507 (REDNERS MARKETS INC), PAG053519 (REDNER'S WAREHOUSE MARKETS INC), PAG053523 (BEDFORD FARM BUR COOP ASSOC)
# and PAG053564 (SCHMIDT BAKING COMPANY); NE0122955 (GOLDEN GABLES CONOCO); TX0126845 (ESPERANZA WATER SERVICE WTP);
# laboratory animal breeders VA0088382 (ENVIGO GLOBAL SERVICES INC) and NY0268992 (TACONIC BIOSCIENCES INC);
# HI0020656 (CAMPBELL INDUSTRIAL PARK, HAWAIIAN MILLING CO); TX0130176 (TUSCANY LAKES); riding clubs KY0076139
# (NORTHERN KENTUCKY SADDLE CLUB) and NM0025453 (THE SHERIFF'S POSSE, INC); a dairy co-operative's plant on a town
# street, WI0062308 (FOREMOST FARMS USA COOP LANCASTER, 932 N MADISON ST, LANCASTER; SIC 0291 its one code); a
# creamery, PA0267139 (LAPP VALLEY CREAMERY, held by OLD RD REALTY LLC); a racetrack's training center, LAU004016
# (EVANGELINE TRAINING CENTER (FORMERLY EVANGELINE DOWNS), an unpermitted facility record). Livestock markets stay:
# they hold animals. The table reaches only permits in by a livestock code (rule 3): a permit EPA's file marks with the
# CAFO component, or a coverage under a general permit for feeding operations, is the agency's own record of a feeding
# operation (racetracks' stables among them: 40 CFR 122.23(b)(4) counts horses), and stays.
NOT_FARMS = frozenset({"NE0052361", "NM0021385", "NM0021580", "IL0063487", "OH0142221", "WA0031496", "PAG053507",
                       "PAG053519", "PAG053523", "PAG053564", "NE0122955", "TX0126845", "VA0088382", "NY0268992",
                       "HI0020656", "TX0130176", "KY0076139", "NM0025453", "WI0062308", "PA0267139", "LAU004016"})
# a master's name that names animals or their operations ("Swine NPDES", "Wet Poultry NPDES", "ECL CAFO")
ANIMAL_WORDS = re.compile(r"\bCAFOs?\b|animal|feedlot|feeding|livestock|swine|cattle|poultry|dairy|milk\s+cow",
                          re.IGNORECASE)
CONSTRUCTION_SERIES = ("PAD", "MSR10")
POTW = "POTW"

# the verdicts of rules 2 and 3 for a livestock-coded permit left out, in fixed words (counted by the readers)
NOT_A_FARM = "permits EPA's file names as another kind of business (livestock code only)"
COVERAGE_OTHER = "coverages under a general permit not for feeding operations (livestock code only)"
STORMWATER = "stormwater permits (livestock code only)"
CONSTRUCTION = "permits of a construction stormwater series (livestock code only)"
POTW_WORDS = "public sewage plants (livestock code only)"
AQUATIC = "fish and other aquatic animal operations (livestock code only)"
HATCHERY = "hatcheries (livestock code only)"
NOT_PRIMARY = "permits whose primary industry code is not a livestock code (livestock code only)"
KEY_WORDS = "key outside its pattern"
NO_CURRENT = "permits with no current version (livestock code only)"
# the classes of a candidate (classify)
NPDES, STATE, UNPERMITTED, MASTER, OTHER = "npdes", "state", "unpermitted", "master", "other"
NOT_FEDERAL = "permits whose type is not an NPDES permit"
MASTER_WORDS = "master general permits (not an operation)"
STATE_COVERAGE = "coverages under a state-issued master general permit (Non-NPDES)"


# ------------------------------------------------------------------ industry codes

def code_kind(scheme: str, code: str) -> str | None:
    """"livestock", "hatchery", "aquatic" or None for an industry code; scheme "SIC" or "NAICS"."""
    c = (code or "").strip()
    if scheme == "SIC":
        if c in HATCHERY_SIC:
            return "hatchery"
        if c in LIVESTOCK_SIC:
            return "livestock"
        return "aquatic" if c in AQUATIC_SIC else None
    if c in HATCHERY_NAICS:
        return "hatchery"
    if c[:4] in LIVESTOCK_NAICS_GROUPS or c in LIVESTOCK_NAICS_CODES:
        return "livestock"
    return "aquatic" if c[:4] == AQUATIC_NAICS_GROUP else None


def keep_sic(row: dict) -> bool:
    return code_kind("SIC", row["SIC_CODE"]) is not None


def keep_naics(row: dict) -> bool:
    return code_kind("NAICS", row["NAICS_CODE"]) is not None


def _primary(r: dict) -> bool:
    return (r["PRIMARY_INDICATOR_FLAG"] or "").strip() == "Y"


def keep_other_primary(scheme: str, numbers):
    """The second pass's row test: a primary row of a code of no kind here, for a number the first pass found."""
    col = "SIC_CODE" if scheme == "SIC" else "NAICS_CODE"
    return lambda r: r["NPDES_ID"] in numbers and _primary(r) and code_kind(scheme, r[col]) is None


def industry_codes(sic_rows, naics_rows, other_sic=(), other_naics=()) -> dict:
    """{permit number: [(kind, primary)]} from the code rows this module names (keep_sic, keep_naics) and, from the
    second pass (keep_other_primary), ("other", True) for each primary row of another code; a permit with only codes
    of no kind here is absent."""
    out = {}
    for scheme, rows, col in (("SIC", sic_rows, "SIC_CODE"), ("NAICS", naics_rows, "NAICS_CODE")):
        for r in rows:
            kind = code_kind(scheme, r[col])
            if kind:
                out.setdefault(r["NPDES_ID"], []).append((kind, _primary(r)))
    for rows in (other_sic, other_naics):
        for r in rows:
            if r["NPDES_ID"] in out:
                out[r["NPDES_ID"]].append(("other", True))
    return out


def coded(codes: dict) -> frozenset:
    """The permit numbers with at least one livestock or hatchery code (the numbers rule 3 decides)."""
    return frozenset(k for k, cs in codes.items() if any(kind in ("livestock", "hatchery") for kind, _p in cs))


def read_codes(ctx, archive: dict, member_rows) -> dict:
    """industry_codes from the archive: the two code members' rows of the codes named here, then each member again
    for the primary rows of other codes of the numbers found (member_rows: us_epa_icis_cafo.member_rows)."""
    sic_rows, _n = member_rows(ctx, archive, SICS, SIC_COLUMNS, keep_sic)
    naics_rows, _n = member_rows(ctx, archive, NAICS, NAICS_COLUMNS, keep_naics)
    first = industry_codes(sic_rows, naics_rows)
    numbers = frozenset(first)
    other_sic, _n = member_rows(ctx, archive, SICS, SIC_COLUMNS, keep_other_primary("SIC", numbers))
    other_naics, _n = member_rows(ctx, archive, NAICS, NAICS_COLUMNS, keep_other_primary("NAICS", numbers))
    return industry_codes(sic_rows, naics_rows, other_sic, other_naics)


def keep_component(row: dict, coded_numbers) -> bool:
    """The component rows a selection needs: every CAF row, and the stormwater rows of livestock-coded numbers."""
    code = row["COMPONENT_TYPE_CODE"]
    return code == CAFO or (code in STORMWATER_COMPONENTS and row["EXTERNAL_PERMIT_NMBR"] in coded_numbers)


# ------------------------------------------------------------------ the selection

def _current(p: dict) -> bool:
    return (p.get("VERSION_NMBR") or "").strip() == "0"


class Selection:
    """The candidates of the farm permit set from the components and the industry codes; keep_permit chooses the
    ICIS_PERMITS rows it needs, decide gives each candidate its verdict (rules 1 to 3)."""

    def __init__(self, components, codes: dict | None = None):
        self.codes = codes or {}
        self.coded = coded(self.codes)
        self.caf = frozenset(c["EXTERNAL_PERMIT_NMBR"] for c in components if c["COMPONENT_TYPE_CODE"] == CAFO)
        self.storm = frozenset(c["EXTERNAL_PERMIT_NMBR"] for c in components
                               if c["COMPONENT_TYPE_CODE"] in STORMWATER_COMPONENTS)
        self.masters: dict = {}         # master number -> (type, name), from its current row (decide)

    def keep_permit(self, p: dict) -> bool:
        """True for a row the selection reads: a candidate's (CAF or coded), a coverage's under a master that may be
        for feeding operations (it carries CAF or is in FARM_MASTERS), and every master general permit's."""
        k, m = p["EXTERNAL_PERMIT_NMBR"], (p.get("MASTER_EXTERNAL_PERMIT_NMBR") or "").strip()
        return (k in self.caf or k in self.coded or p["PERMIT_TYPE_CODE"] in MASTER_TYPES
                or (m and (m in self.caf or m in FARM_MASTERS)))

    def farm_master(self, m: str) -> bool:
        """Rule 2: a master general permit for feeding operations, by its name in the file or FARM_MASTERS."""
        if not m:
            return False
        if m in FARM_MASTERS:
            return True
        if m not in self.caf:
            return False
        name = (self.masters.get(m, ("", ""))[1] or "").strip()
        return name == "" or name.upper() == m or bool(ANIMAL_WORDS.search(name))

    def decide(self, permits) -> dict:
        """{permit number: None (a candidate) or a verdict in fixed words} for every number rules 1 to 3 decide: the
        CAF numbers, the coverages under masters for feeding operations, the livestock-coded numbers. Only current
        versions decide. A CAF number with no current version gets None (the caller's count check finds it)."""
        current = {}
        for p in permits:
            if _current(p):
                current.setdefault(p["EXTERNAL_PERMIT_NMBR"], p)
                if p["PERMIT_TYPE_CODE"] in MASTER_TYPES:
                    self.masters.setdefault(p["EXTERNAL_PERMIT_NMBR"],
                                            (p["PERMIT_TYPE_CODE"], p.get("PERMIT_NAME") or ""))
        out = {k: None for k in self.caf}
        for k, p in current.items():
            if k not in out and p["PERMIT_TYPE_CODE"] == "GPC" and self.farm_master(
                    (p.get("MASTER_EXTERNAL_PERMIT_NMBR") or "").strip()):
                out[k] = None
        for k in self.coded:
            if k in out:
                continue
            p = current.get(k)
            out[k] = NO_CURRENT if p is None else self._coded(k, p)
        return out

    def _coded(self, k: str, p: dict) -> str | None:
        """Rule 3 for a livestock-coded number that is neither CAF nor a coverage under a master for feeding
        operations."""
        m = (p.get("MASTER_EXTERNAL_PERMIT_NMBR") or "").strip()
        if k in NOT_FARMS:
            return NOT_A_FARM
        if p["PERMIT_TYPE_CODE"] == "GPC" and m:
            return COVERAGE_OTHER
        if k in self.storm:
            return STORMWATER
        if k.startswith(CONSTRUCTION_SERIES):
            return CONSTRUCTION
        if (p.get("FACILITY_TYPE_INDICATOR") or "").strip().upper() == POTW:
            return POTW_WORDS
        kinds = self.codes.get(k, [])
        if any(kind == "aquatic" for kind, _p in kinds):
            return AQUATIC
        if not any(kind == "livestock" for kind, _p in kinds):
            return HATCHERY
        if not any(kind == "livestock" and primary for kind, primary in kinds) and any(primary for _k, primary in kinds):
            return NOT_PRIMARY
        return None

    def master_type(self, m: str) -> str | None:
        return self.masters.get((m or "").strip(), (None, ""))[0]


def permit_class(p: dict, master_type: str | None) -> tuple[str, str | None]:
    """(class, words) of a candidate's current version by its type (rule 4); words None for an NPDES farm permit.
    Raises KeyError for a type outside TYPE (the caller's UnknownWord)."""
    t = p["PERMIT_TYPE_CODE"]
    words = TYPE[t]
    if t in MASTER_TYPES:
        return MASTER, MASTER_WORDS
    if t == "UFT":
        return UNPERMITTED, f"{NOT_FEDERAL}: {words}"
    if t == "SIN":
        return STATE, f"{NOT_FEDERAL}: {words}"
    if t not in FEDERAL:
        return OTHER, f"{NOT_FEDERAL}: {words}"
    if t == "GPC" and master_type == STATE_MASTER:
        return STATE, STATE_COVERAGE
    return NPDES, None


class UnknownType(ValueError):
    """A permit type code outside TYPE: the caller's read fails (us_epa_icis_cafo raises UnknownWord)."""


def classify(components, codes: dict, permits) -> dict:
    """{permit number: (class, words)} for every number rules 1 to 3 decide: a candidate's class by its current
    version's type (permit_class), or ("out", the verdict or the reason). A number outside the key's pattern, or a
    candidate with no current version, is ("out", words saying so); a type outside TYPE on any version raises
    UnknownType, as the listing's read fails."""
    permits = list(permits)
    for p in permits:
        if p["PERMIT_TYPE_CODE"] not in TYPE:
            raise UnknownType("permit type code (PERMIT_TYPE_CODE)")
    sel = Selection(components, codes)
    verdicts = sel.decide(permits)
    current = {}
    for p in permits:
        if _current(p):
            current.setdefault(p["EXTERNAL_PERMIT_NMBR"], p)
    out = {}
    for k, v in verdicts.items():
        if v is not None:
            out[k] = ("out", v)
        elif not KEY.fullmatch(k):
            out[k] = ("out", KEY_WORDS)
        elif k not in current:
            out[k] = ("out", "permits with no current version")
        else:
            p = current[k]
            out[k] = permit_class(p, sel.master_type(p.get("MASTER_EXTERNAL_PERMIT_NMBR")))
    return out


def read_farm_permits(ctx, archive: dict) -> dict:
    """classify() from the archive by the operations transport: the two code members, the components and the permit
    file's rows the selection needs (us_epa_icis_cafo.member_rows; archive from us_epa_icis_cafo.archive_info)."""
    from operations.us_epa_icis_cafo import COMPONENT_COLUMNS, COMPONENTS, PERMITS, member_rows
    codes = read_codes(ctx, archive, member_rows)
    numbers = coded(codes)
    components, _n = member_rows(ctx, archive, COMPONENTS, COMPONENT_COLUMNS, lambda c: keep_component(c, numbers))
    sel = Selection(components, codes)
    columns = ("EXTERNAL_PERMIT_NMBR", "VERSION_NMBR", "PERMIT_TYPE_CODE", "PERMIT_NAME",
               "MASTER_EXTERNAL_PERMIT_NMBR", "FACILITY_TYPE_INDICATOR")
    permits, _n = member_rows(ctx, archive, PERMITS, columns, sel.keep_permit)
    return classify(components, codes, permits)
