# BDMA Assignment 1 — MongoDB Schema Design, Data Preparation & Query Analysis

**Student:** Kartik Mathur (Roll No. `075082`)  
**Course:** Big Data Management & Analytics (BDMA), PGDM - BDA (Big Data Analytics), 2026–2028  
**Institution:** FORE School of Management, New Delhi  
**Course Faculty:** Prof. Aditya Dua  
**Database / Collections:** MongoDB Atlas `bdma_assignment1` (`customers`, `orders`)

---

## 1. Domain & Questions Answered
This project models multi-channel Quick-Service Restaurant (QSR) operations for a **fully synthetic** NCR food-delivery brand (*NCR Spice Kitchen*) across Q1 2026 (Jan–Mar 2026), four NCR cities (`Delhi`, `Noida`, `Ghaziabad`, `Gurugram`), and four ordering channels (`Zomato`, `Swiggy`, `Takeaway`, `Dine-in`).

**Core analytical questions:**
1. **High-value aggregator orders (Q1):** Which delivered Zomato orders exceeded ₹1,000, ranked highest to lowest, and what were their delivery times?
2. **Cancellation audit (Q2):** How many clean Q1 2026 orders ended in `Cancelled` status?
3. **Embedded SKU lookup (Q3):** Which orders included flagship dish *Tandoori Chaap* inside the embedded `items` array, and via which channels?
4. **Loyalty-tier revenue join (Q4):** Joining `orders` with `customers` via `$lookup`, what delivered revenue, volume, AOV, and revenue per customer did each loyalty tier generate?

---

## 2. Dataset Source, Generation & Cleaning Rules
- **Source & Licence:** 100% synthetic academic dataset generated programmatically by `assignment1_pipeline.py` using `random.seed(42)`. Contains no real customer PII or proprietary business records.
- **Scale:** 150 unique customers (`CUST_001`–`CUST_150`, CY 2025 signups) and 500 base orders (`ORD_1001`–`ORD_1500`, Q1 2026 transactions).
- **Injected Defects & Remediation (505 raw → 495 clean orders):**
  - 5 duplicate order IDs (`ORD_1001`–`ORD_1005`) removed (keeping first occurrence).
  - 5 orphan foreign keys (`ORD_1014`–`ORD_1018` → `CUST_9913`–`CUST_9917`) dropped.
  - 8 inconsistent channel labels (`"zomato "`, `"SWIGGY"` on `ORD_1006`–`ORD_1013`) standardized via `.strip().title()`.
  - 4 string-typed prices and negative quantities (`qty: -1` on `ORD_1019`–`ORD_1022`) cast to `int` and repaired via `abs()`.
  - 4 totals reconciled against embedded line items (`ORD_1023`–`ORD_1025` set to `99999`, plus cascading fix on `ORD_1022` from ₹720 → ₹240).
- **Zero-Defect Checks Also Executed:** Required-field missing/null checks (`0` unexpected nulls on required fields; `163` nulls in `delivery_time_mins` = 106 Takeaway/Dine-in + 56 Cancelled/Pending aggregator + 1 flagged edge case `ORD_1011`), ISO-8601 date validation (`0` invalid dates), and IQR outlier checks (`₹190–₹2,220`, upper fence `₹2,487.50`, `0` statistical outliers).
- **Date Storage Note:** `signup_date` and `order_date` are stored as ISO-8601 strings (sort chronologically; native BSON `Date`/`ISODate` is recommended for production date arithmetic).

---

## 3. Repository Structure
```text
bdma-075082/
└── assignment1/
    ├── README.md
    ├── .gitignore
    ├── .env.example
    ├── assignment1_pipeline.py
    ├── run_queries.py
    ├── raw_customers.json
    ├── raw_orders.json
    ├── clean_customers.json
    ├── clean_orders.json
    ├── query_outputs.txt
    ├── Assignment1_Report_KartikMathur_075082.pdf
    └── Assignment1_Report_KartikMathur_075082.docx
```

---

## 4. Setup & Execution Order

### Prerequisites
- Python 3.10+
- MongoDB Atlas cluster (or local MongoDB instance)
- Python packages:
```bash
pip install pymongo python-dotenv
```

### Configure Credentials Safely (Never Commit `.env`!)
1. Copy `.env.example` to `.env`:
   - Windows (CMD): `copy .env.example .env`
   - macOS/Linux: `cp .env.example .env`
2. Open `.env` and replace the placeholder with your MongoDB Atlas URI:
   ```text
   MONGODB_URI=mongodb+srv://<username>:<password>@<cluster-host>/
   ```
3. Confirm `.gitignore` excludes `.env` before running `git add`.

### Run Order
1. **Generate, clean, validate & load to Atlas:**
   ```bash
   py assignment1_pipeline.py
   ```
   *(If `MONGODB_URI` is not set, it still generates/validates all JSON files locally and prints the audit log.)*
2. **Execute Queries 1–4 + verification stats & write `query_outputs.txt`:**
   ```bash
   py run_queries.py
   ```

---

## 5. Expected Reconciled Results (`random.seed(42)`)
- **Collections loaded:** `customers` = **150 docs** (17.26 kB data), `orders` = **495 docs** (183.05 kB data)
- **Order status split:** Delivered = **426** (86.06%), Cancelled = **46** (9.29%, Query 2), Pending = **23** (4.65%)
- **Query 1 (Zomato, Delivered, > ₹1,000):** 83 qualifying orders; Top 5 = `ORD_1239` (₹2,190, 59m), `ORD_1114` (₹2,040, 27m), `ORD_1488` (₹1,980, 52m), `ORD_1107` (₹1,940, 46m), `ORD_1139` (₹1,920, 28m); mean delivery time = **42.8 min** (*n* = 82 non-null, excluding `ORD_1011`).
- **Query 3 (*Tandoori Chaap* embedded lookup):** **167** orders (33.74% attach rate); channel split: Zomato 75, Swiggy 56, Takeaway 21, Dine-in 15.
- **Query 4 (`$lookup` loyalty tiers, Delivered = ₹3,92,550):**
  - **Bronze:** 61 customers | 167 orders | ₹1,58,560 (40.39%) | AOV ₹949.46 | ₹2,599.34/cust
  - **Gold:** 52 customers | 154 orders | ₹1,41,140 (35.95%) | AOV ₹916.49 | ₹2,714.23/cust
  - **Silver:** 37 customers | 105 orders | ₹92,850 (23.65%) | AOV ₹884.29 | ₹2,509.46/cust

---

## 6. Limitations
- Fully synthetic Q1 2026 dataset (150 customers, 6 menu items); patterns reflect generation weights rather than real consumer behaviour.
- Excludes payments, discounts, refunds, addresses, and inventory data.
- `ORD_1011` (`Delivered`, `Zomato`, `delivery_time_mins: null`) originated as a `Dine-in` record overwritten during defect injection and is excluded from delivery-SLA averages.
- Correlations/co-occurrences (e.g., *Tandoori Chaap* + *Hakka Noodles*) are descriptive observations, not causal claims.

---

## 7. AI-Assistant Disclosure
An AI assistant (Gemini) was used to help refine the report formatting, verify validation checks/summary tables, refactor scripts to read `MONGODB_URI` from `.env`, and draft this `README.md`; all schema choices, execution on MongoDB Atlas, numbers, and conclusions were verified by the student.
