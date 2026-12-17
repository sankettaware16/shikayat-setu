"""Builds the authoring plan for the sample complaint set (incident ids, wards, languages)."""
import json
from pathlib import Path

LANGS = ["en", "hi", "mr", "bn", "ta", "te", "gu", "kn", "ml", "pa", "or", "ur", "as", "hi-Latn"]
WARDS = ["Gandhi Nagar", "Shivaji Chowk", "Nehru Colony", "Station Road", "Ambedkar Nagar", "Rajiv Colony",
         "Subhash Market", "Tilak Road", "Azad Maidan", "Indira Nagar", "Patel Chowk", "Shastri Nagar"]
PARTS = {
    "A": [("water_supply", "WAT"), ("sewerage_drainage", "SEW"), ("roads_footpaths", "ROD"),
          ("street_lighting", "LGT"), ("solid_waste", "SWM")],
    "B": [("electricity", "ELE"), ("public_health", "HLT"), ("police_safety", "POL"),
          ("ration_pds", "PDS"), ("pensions_welfare", "PEN")],
    "C": [("revenue_land", "REV"), ("school_education", "EDU"), ("public_transport", "TRN"),
          ("stray_animals", "ANI"), ("building_encroachment", "BLD")],
}
n = 0
for part, depts in PARTS.items():
    plan = []
    for dept, code in depts:
        for i in range(10):
            langs = [LANGS[(4 * n + j) % len(LANGS)] for j in range(4)]
            # incidents come in pairs sharing a subtype; 5 apart keeps their wards different
            ward = WARDS[(n * 5 + (i % 2) * 3) % len(WARDS)]
            plan.append({"incident_id": f"{code}-{i + 1:02d}", "department": dept,
                         "subtype_pair": i // 2 + 1, "ward": ward, "langs": langs})
            n += 1
    Path(f"data/raw/plan_{part}.json").write_text(json.dumps(plan, indent=1))
    print(part, len(plan))
