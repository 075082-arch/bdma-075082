"""
BDMA Assignment 1 — Synthetic Data Generation, Validation & MongoDB Atlas Loader
Author: Kartik Mathur (Roll No. 075082)
Program: PGDM (BDA), FORE School of Management

Generates a reproducible synthetic QSR dataset (random.seed(42)), injects controlled
defects to test validation, runs the full dataset quality checklist (duplicates,
missing/null values, dates, category variants, data types/ranges, outliers, broken
foreign keys, arithmetic reconciliation, and post-cleaning re-check), writes raw and
clean JSON files, and optionally uploads to MongoDB Atlas using MONGODB_URI from .env.
"""

import copy
import json
import os
import random
from collections import Counter
from datetime import datetime, timedelta

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


DB_NAME = "bdma_assignment1"


def generate_raw_data(seed: int = 42):
    random.seed(seed)
    cities = ["Delhi", "Noida", "Ghaziabad", "Gurugram"]
    tiers = ["Bronze", "Silver", "Gold"]
    menu = [
        ("Tandoori Chaap", "Starters", 220),
        ("Paneer Tikka", "Starters", 260),
        ("Dal Makhani", "Main Course", 250),
        ("Veg Biryani", "Main Course", 240),
        ("Hakka Noodles", "Indo-Chinese", 190),
        ("Chilli Paneer", "Indo-Chinese", 230),
    ]

    raw_customers = []
    for i in range(1, 151):
        raw_customers.append({
            "_id": f"CUST_{i:03d}",
            "name": f"Customer {i}",
            "city": random.choice(cities),
            "loyalty_tier": random.choice(tiers),
            "signup_date": (
                datetime(2025, 1, 1) + timedelta(days=random.randint(0, 365))
            ).strftime("%Y-%m-%d"),
        })

    raw_orders = []
    start_date = datetime(2026, 1, 1)
    for i in range(1, 501):
        cust_id = f"CUST_{random.randint(1, 150):03d}"
        channel = random.choices(
            ["Zomato", "Swiggy", "Takeaway", "Dine-in"],
            weights=[40, 35, 15, 10],
        )[0]
        status = random.choices(
            ["Delivered", "Cancelled", "Pending"],
            weights=[86, 10, 4],
        )[0]
        chosen_items = random.sample(menu, k=random.randint(1, 3))
        items = [
            {
                "item_name": m[0],
                "category": m[1],
                "qty": random.randint(1, 3),
                "unit_price_inr": m[2],
            }
            for m in chosen_items
        ]
        total = sum(x["qty"] * x["unit_price_inr"] for x in items)
        del_time = (
            random.randint(18, 65)
            if (status == "Delivered" and channel in ["Zomato", "Swiggy"])
            else None
        )

        raw_orders.append({
            "_id": f"ORD_{1000 + i}",
            "customer_id": cust_id,
            "order_date": (
                start_date
                + timedelta(days=random.randint(0, 89), hours=random.randint(11, 22))
            ).isoformat()
            + "Z",
            "channel": channel,
            "order_status": status,
            "delivery_time_mins": del_time,
            "items": items,
            "total_amount_inr": total,
        })

    # Controlled anomaly injection (25 affected records / 26 audit flags)
    raw_orders.append(copy.deepcopy(raw_orders[0]))
    raw_orders.extend([copy.deepcopy(raw_orders[i]) for i in range(1, 5)])
    for idx in range(5, 13):
        raw_orders[idx]["channel"] = "zomato " if idx % 2 == 0 else "SWIGGY"
    for idx in range(13, 18):
        raw_orders[idx]["customer_id"] = f"CUST_99{idx}"
    for idx in range(18, 22):
        raw_orders[idx]["items"][0]["unit_price_inr"] = str(
            raw_orders[idx]["items"][0]["unit_price_inr"]
        )
        raw_orders[idx]["items"][0]["qty"] = -1
    for idx in range(22, 25):
        raw_orders[idx]["total_amount_inr"] = 99999

    return raw_customers, raw_orders


def clean_and_validate(raw_customers, raw_orders):
    valid_cust_ids = {c["_id"] for c in raw_customers}
    seen_orders = set()
    clean_orders = []
    log = {
        "duplicates_removed": 0,
        "channels_standardized": 0,
        "orphans_removed": 0,
        "types_and_negatives_fixed": 0,
        "totals_reconciled": 0,
    }

    for doc in copy.deepcopy(raw_orders):
        if doc["_id"] in seen_orders:
            log["duplicates_removed"] += 1
            continue
        seen_orders.add(doc["_id"])

        if doc["customer_id"] not in valid_cust_ids:
            log["orphans_removed"] += 1
            continue

        std_channel = doc["channel"].strip().title().replace("Dine-In", "Dine-in")
        if std_channel != doc["channel"]:
            doc["channel"] = std_channel
            log["channels_standardized"] += 1

        fixed_item = False
        for item in doc["items"]:
            if isinstance(item["unit_price_inr"], str):
                item["unit_price_inr"] = int(item["unit_price_inr"])
                fixed_item = True
            if item["qty"] <= 0:
                item["qty"] = abs(item["qty"])
                fixed_item = True
        if fixed_item:
            log["types_and_negatives_fixed"] += 1

        expected_total = sum(x["qty"] * x["unit_price_inr"] for x in doc["items"])
        if doc["total_amount_inr"] != expected_total:
            doc["total_amount_inr"] = expected_total
            log["totals_reconciled"] += 1

        clean_orders.append(doc)

    return clean_orders, log


def run_quality_checks(customers, orders):
    cust_ids = {c["_id"] for c in customers}
    req_cust_nulls = sum(
        1 for c in customers
        for k in ("_id", "name", "city", "loyalty_tier", "signup_date")
        if c.get(k) in (None, "")
    )
    req_ord_nulls = sum(
        1 for o in orders
        for k in ("_id", "customer_id", "order_date", "channel", "order_status", "items", "total_amount_inr")
        if o.get(k) in (None, "")
    )
    unexpected_del_nulls = [
        o["_id"] for o in orders
        if o["channel"] in ("Zomato", "Swiggy")
        and o["order_status"] == "Delivered"
        and o["delivery_time_mins"] is None
    ]
    bad_signup_dates = [
        c["_id"] for c in customers
        if not ("2025-01-01" <= c["signup_date"] <= "2025-12-31")
    ]
    bad_order_dates = [
        o["_id"] for o in orders
        if not ("2026-01-01T00:00:00Z" <= o["order_date"] <= "2026-03-31T23:59:59Z")
    ]
    bad_fks = [o["_id"] for o in orders if o["customer_id"] not in cust_ids]
    bad_totals = [
        o["_id"] for o in orders
        if o["total_amount_inr"] != sum(i["qty"] * i["unit_price_inr"] for i in o["items"])
    ]
    def _quantile(vals, p):
        pos = (len(vals) - 1) * p
        lo = int(pos)
        hi = min(lo + 1, len(vals) - 1)
        return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)

    totals = sorted(o["total_amount_inr"] for o in orders)
    q1 = _quantile(totals, 0.25)
    q3 = _quantile(totals, 0.75)
    iqr_upper = q3 + 1.5 * (q3 - q1)
    del_times = [o["delivery_time_mins"] for o in orders if o["delivery_time_mins"] is not None]
    return {
        "customer_pk_unique": len(cust_ids) == len(customers),
        "order_pk_unique": len({o["_id"] for o in orders}) == len(orders),
        "req_customer_nulls": req_cust_nulls,
        "req_order_nulls": req_ord_nulls,
        "delivery_time_null_total": sum(1 for o in orders if o["delivery_time_mins"] is None),
        "unexpected_delivery_nulls": unexpected_del_nulls,
        "invalid_signup_dates": len(bad_signup_dates),
        "invalid_order_dates": len(bad_order_dates),
        "orphan_fks_remaining": len(bad_fks),
        "bad_totals_remaining": len(bad_totals),
        "basket_total_range_inr": [min(totals), max(totals)],
        "iqr_q1_q3_upper_fence": [q1, q3, iqr_upper],
        "delivery_time_range_mins": [min(del_times), max(del_times)],
        "delivery_time_mean_mins": round(sum(del_times) / len(del_times), 1),
        "status_counts": dict(Counter(o["order_status"] for o in orders)),
    }


def upload_to_atlas(customers, orders, uri: str):
    import pymongo

    client = pymongo.MongoClient(uri)
    db = client[DB_NAME]
    db["customers"].drop()
    db["orders"].drop()
    db["customers"].insert_many(customers)
    db["orders"].insert_many(orders)
    print(f"SUCCESS! Uploaded to MongoDB Atlas database '{DB_NAME}'.")
    print(
        f"Counts: {{'customers': {db['customers'].count_documents({})}, "
        f"'orders': {db['orders'].count_documents({})}}}"
    )


def main():
    raw_customers, raw_orders = generate_raw_data(seed=42)
    with open("raw_customers.json", "w", encoding="utf-8") as f:
        json.dump(raw_customers, f, indent=2)
    with open("raw_orders.json", "w", encoding="utf-8") as f:
        json.dump(raw_orders, f, indent=2)

    clean_orders, log = clean_and_validate(raw_customers, raw_orders)
    with open("clean_customers.json", "w", encoding="utf-8") as f:
        json.dump(raw_customers, f, indent=2)
    with open("clean_orders.json", "w", encoding="utf-8") as f:
        json.dump(clean_orders, f, indent=2)

    print("=== VALIDATION & CLEANING LOG ===")
    print(f"Raw Orders: {len(raw_orders)}  -->  Clean Orders: {len(clean_orders)}")
    for k, v in log.items():
        print(f"  - {k}: {v}")

    print("\n=== POST-CLEANING QUALITY CHECKS ===")
    checks = run_quality_checks(raw_customers, clean_orders)
    for k, v in checks.items():
        print(f"  - {k}: {v}")

    uri = os.getenv("MONGODB_URI", "").strip()
    if uri:
        upload_to_atlas(raw_customers, clean_orders, uri)
    else:
        print("\nMONGODB_URI not set in environment/.env — skipping Atlas upload.")
        print("Copy .env.example to .env, add your connection string, and re-run to upload.")


if __name__ == "__main__":
    main()
