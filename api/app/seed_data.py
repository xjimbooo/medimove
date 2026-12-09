"""Made-up demo catalogue: suppliers, locations, items and how much each ward uses.

All names, prices and numbers are invented for the demo.
"""

# (name, phone, email, lead_time_days)
SUPPLIERS = [
    ("Kinta MedSupply (demo)", "+60 5-000 1001", "orders@kinta-medsupply.example", 3),
    ("Selatan Clinical Distributors (demo)", "+60 7-000 2002", "sales@selatan-clinical.example", 5),
    ("Nusantara Care Supplies (demo)", "+60 3-000 3003", "po@nusantara-care.example", 7),
]

# (code, name, kind, map_x, map_y, use_factor): use_factor scales each item's typical ward use.
LOCATIONS = [
    ("STORE", "Central Store", "store", 80, 220, 0.0),
    ("WARD-A", "Ward A (Medical)", "ward", 260, 80, 1.2),
    ("WARD-B", "Ward B (Surgical)", "ward", 440, 80, 1.0),
    ("WARD-C", "Ward C (Orthopaedic)", "ward", 620, 80, 0.7),
    ("WARD-D", "Ward D (Paediatric)", "ward", 620, 360, 0.6),
    ("ICU", "Intensive Care Unit", "icu", 440, 360, 1.5),
    ("ED", "Emergency Department", "emergency", 260, 360, 1.8),
    ("OT", "Operating Theatre", "theatre", 80, 360, 1.0),
    # Not a place: holds stock between a runner's scan out and scan in.
    ("IN-TRANSIT", "In transit", "transit", 0, 0, 0.0),
]

# (sku, name, category, unit, pack_size, unit_cost_rm, supplier_index, typical_use_per_day_in_a_ward,
#  shelf_life_days, used_in): used_in limits which kinds of location stock it (None = all).
ITEMS = [
    ("IV-001", "IV administration set", "IV & infusion", "each", 1, 4.50, 0, 20, 730, None),
    ("IV-002", "IV cannula 18G", "IV & infusion", "each", 1, 2.80, 0, 4, 1095, ("ward", "icu", "emergency", "theatre")),
    ("IV-003", "IV cannula 20G", "IV & infusion", "each", 1, 2.80, 0, 8, 1095, None),
    ("IV-004", "IV cannula 22G", "IV & infusion", "each", 1, 2.80, 0, 6, 1095, None),
    ("IV-005", "Extension tubing 150 cm", "IV & infusion", "each", 1, 3.20, 0, 6, 730, None),
    ("IV-006", "Three-way stopcock", "IV & infusion", "each", 1, 1.90, 0, 8, 1095, None),
    ("IV-007", "Transparent IV dressing", "IV & infusion", "each", 1, 1.60, 1, 10, 730, None),
    ("SY-001", "Syringe 3 ml", "Syringes & needles", "each", 1, 0.25, 1, 40, 1825, None),
    ("SY-002", "Syringe 10 ml", "Syringes & needles", "each", 1, 0.35, 1, 35, 1825, None),
    ("SY-003", "Syringe 50 ml (pump)", "Syringes & needles", "each", 1, 1.40, 1, 6, 1825, ("ward", "icu", "theatre")),
    ("SY-004", "Hypodermic needle 23G", "Syringes & needles", "each", 1, 0.12, 1, 40, 1825, None),
    ("SY-005", "Insulin syringe 1 ml", "Syringes & needles", "each", 1, 0.30, 1, 12, 1825, ("ward", "icu")),
    ("PPE-001", "Nitrile exam gloves M (box 100)", "Gloves & PPE", "box", 100, 22.00, 2, 3, 1095, None),
    ("PPE-002", "Nitrile exam gloves L (box 100)", "Gloves & PPE", "box", 100, 22.00, 2, 2, 1095, None),
    ("PPE-003", "Sterile surgical gloves size 7", "Gloves & PPE", "pair", 1, 2.10, 2, 10, 1095, ("ward", "icu", "theatre")),
    ("PPE-004", "Surgical mask (box 50)", "Gloves & PPE", "box", 50, 9.50, 2, 2, 1095, None),
    ("PPE-005", "N95 respirator", "Gloves & PPE", "each", 1, 3.80, 2, 6, 1095, ("ward", "icu", "emergency")),
    ("PPE-006", "Isolation gown", "Gloves & PPE", "each", 1, 2.40, 2, 12, 1825, None),
    ("WC-001", "Gauze swab 10x10 cm (pack 10)", "Wound care", "pack", 10, 1.20, 1, 15, 1095, None),
    ("WC-002", "Adhesive dressing 10x10 cm", "Wound care", "each", 1, 0.90, 1, 12, 1095, None),
    ("WC-003", "Crepe bandage 10 cm", "Wound care", "each", 1, 1.50, 1, 5, 1825, None),
    ("WC-004", "Micropore tape 2.5 cm", "Wound care", "roll", 1, 1.80, 1, 4, 1095, None),
    ("WC-005", "Alcohol swab (box 100)", "Wound care", "box", 100, 4.50, 1, 2, 1095, None),
    ("CT-001", "Foley catheter 14Fr", "Catheters & tubes", "each", 1, 5.60, 0, 2, 1095, ("ward", "icu", "emergency", "theatre")),
    ("CT-002", "Urine drainage bag 2 L", "Catheters & tubes", "each", 1, 2.20, 0, 3, 1095, ("ward", "icu", "emergency", "theatre")),
    ("CT-003", "Nasogastric tube 16Fr", "Catheters & tubes", "each", 1, 3.90, 0, 1, 1095, ("ward", "icu", "emergency")),
    ("CT-004", "Suction catheter 12Fr", "Catheters & tubes", "each", 1, 1.10, 0, 8, 1095, ("ward", "icu", "emergency", "theatre")),
    ("SP-001", "Blood collection tube EDTA", "Specimen", "each", 1, 0.60, 1, 15, 540, ("ward", "icu", "emergency")),
    ("SP-002", "Specimen container 60 ml", "Specimen", "each", 1, 0.40, 1, 6, 1095, None),
    ("SP-003", "Blood glucose test strip (box 50)", "Specimen", "box", 50, 38.00, 2, 1, 540, ("ward", "icu", "emergency")),
    # IV fluid bags: one is used each time a patient's drip is changed (see the dripometer).
    ("FL-001", "Normal saline 0.9% 500 mL", "IV fluids", "bag", 1, 3.20, 2, 6, 730, ("ward", "icu", "emergency", "theatre")),
    ("FL-002", "Normal saline 0.9% 1 L", "IV fluids", "bag", 1, 4.50, 2, 8, 730, ("ward", "icu", "emergency", "theatre")),
    ("FL-003", "Hartmann's solution 1 L", "IV fluids", "bag", 1, 5.50, 2, 5, 730, ("ward", "icu", "emergency", "theatre")),
    ("FL-004", "Dextrose 5% 500 mL", "IV fluids", "bag", 1, 3.80, 2, 3, 730, ("ward", "icu", "emergency")),
    ("FL-005", "Dextrose saline 1 L", "IV fluids", "bag", 1, 5.00, 2, 3, 730, ("ward", "icu", "emergency")),
]

# Days of stock a location holds: below MIN_DAYS is low, PAR_DAYS is the top-up target.
MIN_DAYS, PAR_DAYS, MAX_DAYS = 1, 3, 5
STORE_DAYS = 30  # the central store holds about a month of the hospital's use

HISTORY_DAYS = 90

# Story setup (see docs/PLAN.md section 8). Applied after the normal opening stock.
# Ward C holds far more IV sets than it uses, and one batch expires in 14 days.
STORY = {
    "item": "IV-001",
    "donor": "WARD-C",
    "donor_batches": [(60, 14), (60, 200)],  # (qty, days to expiry)
    "receiver": "WARD-B",
}

# A few deliberate problems so every status shows on day one: (location, sku, kind, detail)
SCENARIOS = [
    ("WARD-D", "CT-003", "out", None),  # nasogastric tubes ran out in paediatrics
    ("ED", "PPE-005", "low", 0.5),  # N95s below minimum in emergency (x min)
    ("WARD-A", "SY-002", "low", 0.6),
    ("ICU", "SY-003", "low", 0.4),
    ("WARD-A", "WC-001", "expired", 3),  # a batch that expired 3 days ago, still on the shelf
    ("OT", "PPE-003", "expiring", 10),  # sterile gloves expiring in 10 days
    ("ICU", "SP-001", "expiring", 21),
    ("STORE", "SP-003", "expiring", 25),
    ("STORE", "PPE-005", "store_low", 0.15),  # store down to ~5 days of N95s: time to reorder
]
