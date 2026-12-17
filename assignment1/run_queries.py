"""
BDMA Assignment 1 — MongoDB Analytical & Verification Queries
Author: Kartik Mathur (Roll No. 075082)

Reads MONGODB_URI securely from environment / .env (NEVER hardcode credentials).
Executes Queries 1–4 plus supplementary verification counts/averages for the
headline numbers cited in the report (83 qualifying Zomato orders, 42.8 min mean
across n=82 non-null records excluding ORD_1011, and 167 Tandoori Chaap orders),
and writes output to query_outputs.txt.
"""

import json
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import pymongo


DB_NAME = "bdma_assignment1"


def main():
    uri = os.getenv("MONGODB_URI", "").strip()
    if not uri:
        print(
            "ERROR: MONGODB_URI environment variable is not set.\n"
            "Copy .env.example to .env, paste your Atlas connection string into "
            "MONGODB_URI=..., then re-run: py run_queries.py",
            file=sys.stderr,
        )
        sys.exit(1)

    db = pymongo.MongoClient(uri)[DB_NAME]
    orders = db["orders"]

    q1 = list(
        orders.find(
            {
                "channel": "Zomato",
                "order_status": "Delivered",
                "total_amount_inr": {"$gt": 1000},
            },
            {
                "_id": 1,
                "customer_id": 1,
                "total_amount_inr": 1,
                "delivery_time_mins": 1,
            },
        )
        .sort("total_amount_inr", -1)
        .limit(5)
    )

    q2 = orders.count_documents({"order_status": "Cancelled"})

    q3 = list(
        orders.find(
            {"items.item_name": "Tandoori Chaap"},
            {
                "_id": 1,
                "channel": 1,
                "total_amount_inr": 1,
                "items.item_name": 1,
            },
        ).limit(5)
    )

    q4 = list(
        orders.aggregate([
            {"$match": {"order_status": "Delivered"}},
            {
                "$lookup": {
                    "from": "customers",
                    "localField": "customer_id",
                    "foreignField": "_id",
                    "as": "cust",
                }
            },
            {"$unwind": "$cust"},
            {
                "$group": {
                    "_id": "$cust.loyalty_tier",
                    "total_revenue_inr": {"$sum": "$total_amount_inr"},
                    "order_count": {"$sum": 1},
                }
            },
            {"$sort": {"total_revenue_inr": -1}},
        ])
    )

    output = (
        "\n--- QUERY 1: Filter + Projection + Sort (Delivered Zomato Orders > INR 1000) ---\n"
        + json.dumps(q1, indent=2)
        + "\n\n--- QUERY 2: Count Documents (Cancelled Orders) ---\n"
        + f"Cancelled Orders Count: {q2}\n"
        + "\n--- QUERY 3: Embedded Array Query (Orders with 'Tandoori Chaap') ---\n"
        + json.dumps(q3, indent=2)
        + "\n\n--- QUERY 4: Referenced Join ($lookup Revenue by Customer Loyalty Tier) ---\n"
        + json.dumps(q4, indent=2)
        + "\n"
    )
    print(output)
    with open("query_outputs.txt", "w", encoding="utf-8") as f:
        f.write(output)

    # Supplementary verification counts cited in the report
    q1_verify = list(
        orders.aggregate([
            {
                "$match": {
                    "channel": "Zomato",
                    "order_status": "Delivered",
                    "total_amount_inr": {"$gt": 1000},
                }
            },
            {
                "$group": {
                    "_id": None,
                    "qualifying_orders": {"$sum": 1},
                    "non_null_delivery_n": {
                        "$sum": {"$cond": [{"$ne": ["$delivery_time_mins", None]}, 1, 0]}
                    },
                    "avg_delivery_mins": {"$avg": "$delivery_time_mins"},
                }
            },
        ])
    )
    q3_total = orders.count_documents({"items.item_name": "Tandoori Chaap"})
    q3_by_channel = list(
        orders.aggregate([
            {"$match": {"items.item_name": "Tandoori Chaap"}},
            {"$group": {"_id": "$channel", "orders": {"$sum": 1}}},
            {"$sort": {"orders": -1}},
        ])
    )
    print("--- SUPPLEMENTARY VERIFICATION (REPORT RECONCILIATION) ---")
    print("Query 1 full stats:", json.dumps(q1_verify, indent=2))
    print(f"Query 3 total Tandoori Chaap orders: {q3_total}")
    print("Query 3 by channel:", json.dumps(q3_by_channel, indent=2))


if __name__ == "__main__":
    main()
