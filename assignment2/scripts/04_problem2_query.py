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
OUTPUT_PATH = ROOT_DIR / "assignment2" / "outputs" / "problem2_results.json"

SEGMENT_FLOOR = 100     # Minimum completed check-outs for Pipeline 2A (segment level)
COHORT_FLOOR = 50       # Minimum completed check-outs for Pipeline 2B (segment x repeat guest)

client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
col = client[DB_NAME][COLLECTION_NAME]

# -------------------------------------------------------------------------
# PIPELINE 2A: Measurement Distortion Diagnostic (All Paid vs. Check-Outs)
# -------------------------------------------------------------------------
pipeline_2a = [
    # Stage 1: Filter to valid paid commercial bookings
    {
        "$match": {
            "commercial.market_segment": {"$ne": None},
            "commercial.is_zero_adr": False,
            "stay.is_zero_night": False
        }
    },
    # Stage 2: Build explicit fields showing how null-skipping vs zero-filling changes $avg
    {
        "$addFields": {
            "is_checkout": {"$eq": ["$booking_status.reservation_status", "Check-Out"]},
            "realized_rev_null_if_canceled": {
                "$cond": [
                    {"$eq": ["$booking_status.reservation_status", "Check-Out"]},
                    "$commercial.booking_value_eur",
                    None  # MongoDB $avg skips null -> yields avg per COMPLETED check-out
                ]
            },
            "realized_rev_zero_if_canceled": {
                "$cond": [
                    {"$eq": ["$booking_status.reservation_status", "Check-Out"]},
                    "$commercial.booking_value_eur",
                    0     # Zero-filled -> yields expected realized revenue per BOOKING ATTEMPT
                ]
            }
        }
    },
    # Stage 3: Aggregate per Market Segment
    {
        "$group": {
            "_id": "$commercial.market_segment",
            "total_paid_bookings": {"$sum": 1},
            "completed_checkouts": {"$sum": {"$cond": ["$is_checkout", 1, 0]}},
            "gross_booked_revenue_eur": {"$sum": "$commercial.booking_value_eur"},
            "total_realized_revenue_eur": {"$sum": "$realized_rev_zero_if_canceled"},
            "naive_avg_booked_value_all_eur": {"$avg": "$commercial.booking_value_eur"},
            "avg_realized_per_checkout_eur": {"$avg": "$realized_rev_null_if_canceled"},
            "expected_realized_per_booking_eur": {"$avg": "$realized_rev_zero_if_canceled"}
        }
    },
    # Stage 4: Enforce segment volume floor
    {"$match": {"completed_checkouts": {"$gte": SEGMENT_FLOOR}}},
    # Stage 5: Compute distortion gap and realization rate
    {
        "$project": {
            "_id": 0,
            "market_segment": "$_id",
            "total_paid_bookings": 1,
            "completed_checkouts": 1,
            "checkout_conversion_pct": {
                "$round": [
                    {"$multiply": [{"$divide": ["$completed_checkouts", "$total_paid_bookings"]}, 100]},
                    2
                ]
            },
            "total_realized_revenue_eur": {"$round": ["$total_realized_revenue_eur", 2]},
            "revenue_realization_pct": {
                "$round": [
                    {"$multiply": [{"$divide": ["$total_realized_revenue_eur", "$gross_booked_revenue_eur"]}, 100]},
                    2
                ]
            },
            "naive_avg_booked_value_all_eur": {"$round": ["$naive_avg_booked_value_all_eur", 2]},
            "avg_realized_per_checkout_eur": {"$round": ["$avg_realized_per_checkout_eur", 2]},
            "expected_realized_per_booking_eur": {"$round": ["$expected_realized_per_booking_eur", 2]},
            "naive_overstatement_eur": {
                "$round": [
                    {"$subtract": ["$naive_avg_booked_value_all_eur", "$expected_realized_per_booking_eur"]},
                    2
                ]
            }
        }
    },
    {"$sort": {"total_realized_revenue_eur": -1}}
]

# -------------------------------------------------------------------------
# PIPELINE 2B: Realized Yield on Completed Paid Stays (Repeat vs. First-Time)
# -------------------------------------------------------------------------
pipeline_2b = [
    # Stage 1: Filter strictly to completed, paid check-outs
    {
        "$match": {
            "booking_status.reservation_status": "Check-Out",
            "commercial.market_segment": {"$ne": None},
            "commercial.is_zero_adr": False,
            "stay.is_zero_night": False
        }
    },
    # Stage 2: Split into macro comparison and segment x loyalty breakdown
    {
        "$facet": {
            "macro_repeat_vs_first_time": [
                {
                    "$group": {
                        "_id": "$guests.is_repeated_guest",
                        "completed_stays": {"$sum": 1},
                        "total_realized_revenue_eur": {"$sum": "$commercial.booking_value_eur"},
                        "avg_realized_stay_value_eur": {"$avg": "$commercial.booking_value_eur"},
                        "avg_adr_eur": {"$avg": "$commercial.adr_eur"},
                        "avg_nights": {"$avg": "$stay.total_nights"},
                        "avg_special_requests": {"$avg": "$commercial.special_requests"}
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "guest_type": {"$cond": ["$_id", "Repeat Guest", "First-Time Guest"]},
                        "completed_stays": 1,
                        "total_realized_revenue_eur": {"$round": ["$total_realized_revenue_eur", 2]},
                        "avg_realized_stay_value_eur": {"$round": ["$avg_realized_stay_value_eur", 2]},
                        "avg_adr_eur": {"$round": ["$avg_adr_eur", 2]},
                        "avg_nights": {"$round": ["$avg_nights", 2]},
                        "avg_special_requests": {"$round": ["$avg_special_requests", 2]}
                    }
                },
                {"$sort": {"completed_stays": -1}}
            ],
            "segment_by_guest_type": [
                {
                    "$group": {
                        "_id": {
                            "market_segment": "$commercial.market_segment",
                            "is_repeated_guest": "$guests.is_repeated_guest"
                        },
                        "completed_stays": {"$sum": 1},
                        "total_realized_revenue_eur": {"$sum": "$commercial.booking_value_eur"},
                        "avg_realized_stay_value_eur": {"$avg": "$commercial.booking_value_eur"},
                        "avg_adr_eur": {"$avg": "$commercial.adr_eur"},
                        "avg_nights": {"$avg": "$stay.total_nights"},
                        "room_changes": {"$sum": {"$cond": ["$commercial.room_type_changed", 1, 0]}}
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "market_segment": "$_id.market_segment",
                        "guest_type": {"$cond": ["$_id.is_repeated_guest", "Repeat Guest", "First-Time Guest"]},
                        "completed_stays": 1,
                        "meets_volume_floor": {"$gte": ["$completed_stays", COHORT_FLOOR]},
                        "total_realized_revenue_eur": {"$round": ["$total_realized_revenue_eur", 2]},
                        "avg_realized_stay_value_eur": {"$round": ["$avg_realized_stay_value_eur", 2]},
                        "avg_adr_eur": {"$round": ["$avg_adr_eur", 2]},
                        "avg_nights": {"$round": ["$avg_nights", 2]},
                        "room_change_rate_pct": {
                            "$round": [
                                {"$multiply": [{"$divide": ["$room_changes", "$completed_stays"]}, 100]},
                                2
                            ]
                        }
                    }
                },
                {"$sort": {"meets_volume_floor": -1, "avg_realized_stay_value_eur": -1}}
            ]
        }
    }
]

results_2a = list(col.aggregate(pipeline_2a))
results_2b = list(col.aggregate(pipeline_2b))[0]
client.close()

ranked_cohorts = [r for r in results_2b["segment_by_guest_type"] if r["meets_volume_floor"]]
excluded_cohorts = [r for r in results_2b["segment_by_guest_type"] if not r["meets_volume_floor"]]

# Reconcile total completed paid check-outs across macro vs segment x guest_type
macro_total_stays = sum(r["completed_stays"] for r in results_2b["macro_repeat_vs_first_time"])
cohort_total_stays = sum(r["completed_stays"] for r in results_2b["segment_by_guest_type"])

output = {
    "problem": "Problem 2 - Realized Stay Yield & Measurement Distortion Across Segments and Guest Loyalty",
    "floors_applied": {
        "pipeline_2a_min_checkouts": SEGMENT_FLOOR,
        "pipeline_2b_min_checkouts": COHORT_FLOOR
    },
    "reconciliation_check": {
        "completed_paid_stays_macro": macro_total_stays,
        "completed_paid_stays_by_cohort": cohort_total_stays,
        "reconciles": macro_total_stays == cohort_total_stays
    },
    "pipeline_2a_measurement_distortion": results_2a,
    "pipeline_2b_macro_repeat_vs_first_time": results_2b["macro_repeat_vs_first_time"],
    "pipeline_2b_ranked_cohorts": ranked_cohorts,
    "pipeline_2b_excluded_below_floor": excluded_cohorts
}

with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2)

print(f"Problem 2 complete! Saved to: {OUTPUT_PATH}")
print(f"Internal reconciliation passed: {macro_total_stays == cohort_total_stays} ({macro_total_stays:,} completed paid stays)")

print("\n--- Pipeline 2A: Measurement Distortion (EUR per Booking) ---")
print(f"{'Segment':<15} {'Checkouts':>9} {'Realized %':>10} {'Naive Avg':>10} {'Checkout Avg':>13} {'Expected/Bk':>12} {'Gap EUR':>9}")
print("-" * 84)
for r in results_2a:
    print(
        f"{r['market_segment']:<15} {r['completed_checkouts']:>9,} {r['revenue_realization_pct']:>9.2f}% "
        f"{r['naive_avg_booked_value_all_eur']:>10.2f} {r['avg_realized_per_checkout_eur']:>13.2f} "
        f"{r['expected_realized_per_booking_eur']:>12.2f} {r['naive_overstatement_eur']:>9.2f}"
    )

print("\n--- Pipeline 2B: Macro Repeat vs. First-Time Completed Paid Stays ---")
for r in results_2b["macro_repeat_vs_first_time"]:
    print(
        f"{r['guest_type']:<18} | Stays: {r['completed_stays']:>6,} | "
        f"Avg Value: EUR {r['avg_realized_stay_value_eur']:>6.2f} | "
        f"Avg ADR: EUR {r['avg_adr_eur']:>6.2f} | Avg Nights: {r['avg_nights']:.2f}"
    )