import json
import os
from pathlib import Path
import certifi
from dotenv import load_dotenv
from pymongo import MongoClient

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME", "bdma_assignment2")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "bookings")

CLEAN_REPORT_PATH = ROOT_DIR / "assignment2" / "outputs" / "cleaning_report.json"
RECON_OUTPUT_PATH = ROOT_DIR / "assignment2" / "outputs" / "reconciliation_report.json"

with open(CLEAN_REPORT_PATH, "r", encoding="utf-8") as f:
    targets = json.load(f)["reconciliation_targets"]

client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
col = client[DB_NAME][COLLECTION_NAME]

# Run reconciliation aggregation inside MongoDB
pipeline = [
    {
        "$group": {
            "_id": None,
            "mongo_document_count": {"$sum": 1},
            "mongo_total_booking_value_eur": {"$sum": "$commercial.booking_value_eur"},
            "mongo_canceled_count": {
                "$sum": {"$cond": ["$booking_status.is_canceled", 1, 0]}
            },
            "mongo_completed_checkout_count": {
                "$sum": {
                    "$cond": [
                        {"$eq": ["$booking_status.reservation_status", "Check-Out"]},
                        1,
                        0
                    ]
                }
            }
        }
    }
]

result = list(col.aggregate(pipeline))[0]
client.close()

mongo_vals = {
    "document_count": result["mongo_document_count"],
    "total_booking_value_eur": round(result["mongo_total_booking_value_eur"], 2),
    "canceled_count": result["mongo_canceled_count"],
    "completed_checkout_count": result["mongo_completed_checkout_count"]
}

comparison = {
    "document_count": {
        "cleaned_csv": targets["expected_document_count"],
        "mongodb": mongo_vals["document_count"],
        "match": targets["expected_document_count"] == mongo_vals["document_count"]
    },
    "total_booking_value_eur": {
        "cleaned_csv": targets["expected_total_booking_value_eur"],
        "mongodb": mongo_vals["total_booking_value_eur"],
        "match": abs(targets["expected_total_booking_value_eur"] - mongo_vals["total_booking_value_eur"]) < 0.05
    },
    "canceled_count": {
        "cleaned_csv": targets["expected_canceled_count"],
        "mongodb": mongo_vals["canceled_count"],
        "match": targets["expected_canceled_count"] == mongo_vals["canceled_count"]
    },
    "completed_checkout_count": {
        "cleaned_csv": targets["expected_completed_checkout_count"],
        "mongodb": mongo_vals["completed_checkout_count"],
        "match": targets["expected_completed_checkout_count"] == mongo_vals["completed_checkout_count"]
    }
}

all_passed = all(item["match"] for item in comparison.values())
final_report = {"all_checks_passed": all_passed, "reconciliation": comparison}

with open(RECON_OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(final_report, f, indent=2)

print(json.dumps(final_report, indent=2))