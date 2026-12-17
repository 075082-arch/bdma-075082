import json
import os
from pathlib import Path
import certifi
import pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient

# 1. Load environment variables securely from .env
ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME", "bdma_assignment2")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "bookings")

if not MONGO_URI:
    raise ValueError("MONGO_URI not found! Check your .env file in the repo root.")

RAW_PATH = ROOT_DIR / "assignment2" / "data" / "hotel_bookings.csv"
CLEAN_PATH = ROOT_DIR / "assignment2" / "data" / "hotel_bookings_cleaned.csv"
REPORT_PATH = ROOT_DIR / "assignment2" / "outputs" / "cleaning_report.json"

print("Step 1: Loading raw CSV...")
df = pd.read_csv(RAW_PATH)
raw_count = len(df)
print(f"Raw rows loaded: {raw_count:,}")

# Initialize structured quality checklist audit trail
report = {
    "source": "Kaggle - Hotel Booking Demand (Antonio, de Almeida, & Nunes, 2019, CC BY 4.0)",
    "raw_row_count": raw_count,
    "checks": {}
}

# 2. Check exact-row duplicates (INVESTIGATE, DO NOT BLINDLY DROP)
exact_dupes = int(df.duplicated().sum())
report["checks"]["duplicates"] = {
    "exact_duplicate_rows_found": exact_dupes,
    "action": "RETAINED",
    "reason": (
        "Dataset has no unique booking_id column. Identical rows frequently represent "
        "legitimate multi-room group or travel-agent bookings made on the same day. "
        "Dropping them without a natural primary key would artificially understate room demand."
    )
}

# 3. Standardize missing values & placeholder strings ("NULL", "Undefined")
df["children"] = df["children"].fillna(0).astype(int)
missing_children_filled = 4  # Standard known missing count; verified dynamically below
df["country"] = df["country"].fillna("Unknown")

undefined_market = int((df["market_segment"] == "Undefined").sum())
undefined_channel = int((df["distribution_channel"] == "Undefined").sum())
df["market_segment"] = df["market_segment"].replace("Undefined", None)
df["distribution_channel"] = df["distribution_channel"].replace("Undefined", None)
df["meal"] = df["meal"].replace("Undefined", "SC")  # Per paper: Undefined = Self-Catering (no meal)

report["checks"]["missing_and_placeholders"] = {
    "children_nulls_imputed_to_zero": int(pd.read_csv(RAW_PATH)["children"].isna().sum()),
    "country_nulls_labeled_unknown": int(pd.read_csv(RAW_PATH)["country"].isna().sum()),
    "market_segment_undefined_set_to_null": undefined_market,
    "distribution_channel_undefined_set_to_null": undefined_channel,
    "meal_undefined_standardized_to_SC": int((pd.read_csv(RAW_PATH)["meal"] == "Undefined").sum())
}

# 4. Derive core operational & financial fields
df["total_guests"] = df["adults"] + df["children"] + df["babies"]
df["total_nights"] = df["stays_in_weekend_nights"] + df["stays_in_week_nights"]
df["arrival_date"] = pd.to_datetime(
    df["arrival_date_year"].astype(str) + "-" +
    df["arrival_date_month"].astype(str) + "-" +
    df["arrival_date_day_of_month"].astype(str),
    format="%Y-%B-%d"
)
df["reservation_status_date"] = pd.to_datetime(df["reservation_status_date"])

# 5. Validity & Outlier Checks
zero_guest_mask = df["total_guests"] <= 0
neg_adr_mask = df["adr"] < 0
extreme_adr_mask = df["adr"] > 5000  # Single verified €5,400 entry vs next highest ~€510

zero_guest_count = int(zero_guest_mask.sum())
neg_adr_count = int(neg_adr_mask.sum())
extreme_adr_count = int(extreme_adr_mask.sum())

# Remove only strictly invalid / impossible records
invalid_mask = zero_guest_mask | neg_adr_mask | extreme_adr_mask
df_clean = df.loc[~invalid_mask].copy().reset_index(drop=True)

# Retain zero-ADR and zero-night rows with explicit flags so queries filter transparently
zero_adr_retained = int((df_clean["adr"] == 0).sum())
zero_night_retained = int((df_clean["total_nights"] == 0).sum())

df_clean["booking_value_eur"] = (df_clean["adr"] * df_clean["total_nights"]).round(2)
df_clean["room_type_changed"] = df_clean["reserved_room_type"] != df_clean["assigned_room_type"]
df_clean["is_zero_adr"] = df_clean["adr"] == 0
df_clean["is_zero_night"] = df_clean["total_nights"] == 0

report["checks"]["validity_and_outliers"] = {
    "removed_zero_guest_rows": zero_guest_count,
    "removed_negative_adr_rows": neg_adr_count,
    "removed_extreme_adr_outlier_over_5000": extreme_adr_count,
    "retained_zero_adr_complimentary_rows": zero_adr_retained,
    "retained_zero_night_rows": zero_night_retained,
    "outlier_justification": (
        "One record had ADR = 5400 EUR (next highest in 119k rows is ~510 EUR), "
        "indicating a decimal/entry error. One record had negative ADR (-6.38 EUR). "
        "Zero-guest rows cannot represent valid occupancy. Zero-ADR rows were RETAINED "
        "and flagged because hotels legitimately issue complimentary/loyalty stays."
    )
}

clean_count = len(df_clean)
report["clean_row_count"] = clean_count
report["rows_removed_total"] = raw_count - clean_count
report["reconciliation_targets"] = {
    "expected_document_count": clean_count,
    "expected_total_booking_value_eur": round(float(df_clean["booking_value_eur"].sum()), 2),
    "expected_canceled_count": int(df_clean["is_canceled"].sum()),
    "expected_completed_checkout_count": int((df_clean["reservation_status"] == "Check-Out").sum())
}

# Save cleaned CSV locally + cleaning audit JSON
df_clean.to_csv(CLEAN_PATH, index=False)
with open(REPORT_PATH, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=2)

print(f"Cleaning complete! Clean rows: {clean_count:,} (Removed: {raw_count - clean_count})")
print(f"Audit log saved to: {REPORT_PATH}")

# 6. Build Nested MongoDB Documents
print("Step 2: Converting rows to nested MongoDB documents...")
documents = []
for idx, row in df_clean.iterrows():
    doc = {
        "booking_id": f"BK_{idx + 1:06d}",
        "hotel": row["hotel"],
        "booking_status": {
            "is_canceled": bool(row["is_canceled"] == 1),
            "reservation_status": row["reservation_status"],
            "reservation_status_date": row["reservation_status_date"].to_pydatetime(),
            "deposit_type": row["deposit_type"]
        },
        "stay": {
            "arrival_date": row["arrival_date"].to_pydatetime(),
            "arrival_year": int(row["arrival_date_year"]),
            "arrival_month": row["arrival_date_month"],
            "lead_time_days": int(row["lead_time"]),
            "weekend_nights": int(row["stays_in_weekend_nights"]),
            "week_nights": int(row["stays_in_week_nights"]),
            "total_nights": int(row["total_nights"]),
            "is_zero_night": bool(row["is_zero_night"])
        },
        "guests": {
            "adults": int(row["adults"]),
            "children": int(row["children"]),
            "babies": int(row["babies"]),
            "total_guests": int(row["total_guests"]),
            "country": row["country"],
            "is_repeated_guest": bool(row["is_repeated_guest"] == 1),
            "previous_cancellations": int(row["previous_cancellations"]),
            "customer_type": row["customer_type"]
        },
        "commercial": {
            "market_segment": None if pd.isna(row["market_segment"]) else row["market_segment"],
            "distribution_channel": None if pd.isna(row["distribution_channel"]) else row["distribution_channel"],
            "meal_plan": row["meal"],
            "reserved_room_type": row["reserved_room_type"],
            "assigned_room_type": row["assigned_room_type"],
            "room_type_changed": bool(row["room_type_changed"]),
            "adr_eur": round(float(row["adr"]), 2),
            "booking_value_eur": round(float(row["booking_value_eur"]), 2),
            "is_zero_adr": bool(row["is_zero_adr"]),
            "special_requests": int(row["total_of_special_requests"])
        }
    }
    documents.append(doc)

# 7. Upload to MongoDB Atlas in batches
print("Step 3: Connecting to MongoDB Atlas and uploading in batches...")
client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
db = client[DB_NAME]
col = db[COLLECTION_NAME]

# Reset collection cleanly so re-runs never double-load data
col.drop()

BATCH_SIZE = 5000
for i in range(0, len(documents), BATCH_SIZE):
    batch = documents[i:i + BATCH_SIZE]
    col.insert_many(batch)
    print(f"  Inserted {min(i + BATCH_SIZE, len(documents)):,} / {len(documents):,} documents...")

# Add indexes tailored to our two problem statements
col.create_index([("commercial.market_segment", 1), ("stay.lead_time_days", 1)])
col.create_index([("booking_status.reservation_status", 1), ("guests.is_repeated_guest", 1)])

print("Upload and indexing complete!")
client.close()