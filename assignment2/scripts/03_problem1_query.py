import json
import os
from pathlib import Path
import certifi
from dotenv import load_dotenv
from pymongo import MongoClient

# Load Atlas credentials from repo root .env
ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME", "bdma_assignment2")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "bookings")
OUTPUT_PATH = ROOT_DIR / "assignment2" / "outputs" / "problem1_results.json"

VOLUME_FLOOR = 100  # Minimum bookings per cell before ranking cancellation rates

client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
col = client[DB_NAME][COLLECTION_NAME]

total_collection_docs = col.count_documents({})

# Multi-stage aggregation pipeline for Problem 1
pipeline = [
    # Stage 1: Filter to valid, paid commercial bookings
    {
        "$match": {
            "commercial.market_segment": {"$ne": None},
            "commercial.is_zero_adr": False,
            "stay.is_zero_night": False
        }
    },
    # Stage 2: Bucket lead time into actionable revenue-management windows
    {
        "$addFields": {
            "lead_time_bucket": {
                "$switch": {
                    "branches": [
                        {"case": {"$lte": ["$stay.lead_time_days", 7]}, "then": "0-7 days"},
                        {"case": {"$lte": ["$stay.lead_time_days", 30]}, "then": "8-30 days"},
                        {"case": {"$lte": ["$stay.lead_time_days", 90]}, "then": "31-90 days"},
                        {"case": {"$lte": ["$stay.lead_time_days", 180]}, "then": "91-180 days"}
                    ],
                    "default": "181+ days"
                }
            },
            "canceled_revenue_eur": {
                "$cond": [
                    "$booking_status.is_canceled",
                    "$commercial.booking_value_eur",
                    0
                ]
            },
            "is_non_refund": {
                "$cond": [
                    {"$eq": ["$booking_status.deposit_type", "Non Refund"]},
                    1,
                    0
                ]
            }
        }
    },
    # Stage 3: Group by Market Segment x Lead-Time Bucket
    {
        "$group": {
            "_id": {
                "market_segment": "$commercial.market_segment",
                "lead_time_bucket": "$lead_time_bucket"
            },
            "total_bookings": {"$sum": 1},
            "canceled_bookings": {
                "$sum": {"$cond": ["$booking_status.is_canceled", 1, 0]}
            },
            "gross_booked_revenue_eur": {"$sum": "$commercial.booking_value_eur"},
            "canceled_revenue_eur": {"$sum": "$canceled_revenue_eur"},
            "avg_adr_eur": {"$avg": "$commercial.adr_eur"},
            "non_refund_bookings": {"$sum": "$is_non_refund"}
        }
    },
    # Stage 4: Split into ranked segments (>= floor), excluded small cells (< floor), and totals
    {
        "$facet": {
            "ranked_segments": [
                {"$match": {"total_bookings": {"$gte": VOLUME_FLOOR}}},
                {
                    "$project": {
                        "_id": 0,
                        "market_segment": "$_id.market_segment",
                        "lead_time_bucket": "$_id.lead_time_bucket",
                        "total_bookings": 1,
                        "canceled_bookings": 1,
                        "cancellation_rate_pct": {
                            "$round": [
                                {"$multiply": [{"$divide": ["$canceled_bookings", "$total_bookings"]}, 100]},
                                2
                            ]
                        },
                        "gross_booked_revenue_eur": {"$round": ["$gross_booked_revenue_eur", 2]},
                        "canceled_revenue_eur": {"$round": ["$canceled_revenue_eur", 2]},
                        "revenue_leakage_pct": {
                            "$round": [
                                {"$multiply": [{"$divide": ["$canceled_revenue_eur", "$gross_booked_revenue_eur"]}, 100]},
                                2
                            ]
                        },
                        "avg_adr_eur": {"$round": ["$avg_adr_eur", 2]},
                        "non_refund_share_pct": {
                            "$round": [
                                {"$multiply": [{"$divide": ["$non_refund_bookings", "$total_bookings"]}, 100]},
                                2
                            ]
                        }
                    }
                },
                # Sort by financial materiality (EUR lost), not raw percentage
                {"$sort": {"canceled_revenue_eur": -1}}
            ],
            "excluded_below_volume_floor": [
                {"$match": {"total_bookings": {"$lt": VOLUME_FLOOR}}},
                {
                    "$project": {
                        "_id": 0,
                        "market_segment": "$_id.market_segment",
                        "lead_time_bucket": "$_id.lead_time_bucket",
                        "total_bookings": 1,
                        "canceled_bookings": 1,
                        "cancellation_rate_pct": {
                            "$round": [
                                {"$multiply": [{"$divide": ["$canceled_bookings", "$total_bookings"]}, 100]},
                                2
                            ]
                        },
                        "canceled_revenue_eur": {"$round": ["$canceled_revenue_eur", 2]}
                    }
                },
                {"$sort": {"cancellation_rate_pct": -1}}
            ],
            "population_summary": [
                {
                    "$group": {
                        "_id": None,
                        "analyzed_bookings": {"$sum": "$total_bookings"},
                        "analyzed_canceled_bookings": {"$sum": "$canceled_bookings"},
                        "analyzed_gross_revenue_eur": {"$sum": "$gross_booked_revenue_eur"},
                        "analyzed_canceled_revenue_eur": {"$sum": "$canceled_revenue_eur"}
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "analyzed_bookings": 1,
                        "analyzed_canceled_bookings": 1,
                        "overall_cancellation_rate_pct": {
                            "$round": [
                                {"$multiply": [{"$divide": ["$analyzed_canceled_bookings", "$analyzed_bookings"]}, 100]},
                                2
                            ]
                        },
                        "analyzed_gross_revenue_eur": {"$round": ["$analyzed_gross_revenue_eur", 2]},
                        "analyzed_canceled_revenue_eur": {"$round": ["$analyzed_canceled_revenue_eur", 2]}
                    }
                }
            ]
        }
    }
]

raw_result = list(col.aggregate(pipeline))[0]
client.close()

ranked = raw_result["ranked_segments"]
excluded = raw_result["excluded_below_volume_floor"]
summary = raw_result["population_summary"][0]

# Built-in reconciliation check: ranked + excluded must equal analyzed population
sum_split_bookings = sum(r["total_bookings"] for r in ranked) + sum(e["total_bookings"] for e in excluded)
reconciliation_ok = (sum_split_bookings == summary["analyzed_bookings"])

output = {
    "problem": "Problem 1 - Cancellation Revenue Leakage by Market Segment and Lead-Time Window",
    "volume_floor_applied": VOLUME_FLOOR,
    "population_scope": {
        "total_clean_documents_in_db": total_collection_docs,
        "excluded_complimentary_or_zero_night_or_null_segment": total_collection_docs - summary["analyzed_bookings"],
        "analyzed_paid_bookings": summary["analyzed_bookings"],
        "internal_split_reconciles": reconciliation_ok
    },
    "population_summary": summary,
    "ranked_segments_top_to_bottom": ranked,
    "excluded_small_sample_cells": excluded
}

with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(output, f, indent=2)

print(f"Problem 1 complete! Saved to: {OUTPUT_PATH}")
print(f"Population reconciled: {reconciliation_ok} ({summary['analyzed_bookings']:,} paid bookings)")
print("\nTop 10 Segments by Gross Revenue Lost to Cancellations (EUR):")
print(f"{'Segment':<16} {'Lead Time':<13} {'Bookings':>8} {'Cancel %':>9} {'Lost EUR':>13} {'NonRef %':>9}")
print("-" * 74)
for r in ranked[:10]:
    print(
        f"{r['market_segment']:<16} {r['lead_time_bucket']:<13} "
        f"{r['total_bookings']:>8,} {r['cancellation_rate_pct']:>8.2f}% "
        f"{r['canceled_revenue_eur']:>13,.2f} {r['non_refund_share_pct']:>8.2f}%"
    )
print(f"\nSmall-sample cells excluded (< {VOLUME_FLOOR} bookings): {len(excluded)}")