# Dataset Quality Checklist & Cleaning Log — Assignment 2

All validation, cleaning, and upload steps are reproducible via `assignment2/scripts/01_clean_and_load.py` and independently verified against MongoDB Atlas via `assignment2/scripts/02_reconcile.py`. Full machine-readable logs are saved in `assignment2/outputs/cleaning_report.json` and `assignment2/outputs/reconciliation_report.json`.

---

## 1. Record Count Reconciliation (Before vs. After Cleaning)

| Stage / Quality Rule | Record Count | Share of Raw | Action & Rationale |
|---|---:|---:|---|
| **Raw CSV Rows Loaded (`hotel_bookings.csv`)** | **119,390** | **100.00%** | Original Kaggle export (Antonio et al., 2019) |
| Zero-Guest Ghost Records (`total_guests <= 0`) | -180 | -0.15% | **Removed:** Physically impossible occupancy (0 adults, 0 children, 0 babies) |
| Negative ADR (`adr < 0`) | -1 | -0.00% | **Removed:** Invalid negative room rate (-6.38 EUR accounting error) |
| Extreme ADR Data-Entry Outlier (`adr > 5,000`) | -1 | -0.00% | **Removed:** Single €5,400/night error (>10x next highest valid rate of ~€510) |
| **Total Rows Removed** | **-182** | **-0.15%** | Only strictly impossible or erroneous records removed |
| **Clean Documents Loaded to MongoDB Atlas** | **119,208** | **99.85%** | Verified 1:1 match with `bdma_assignment2.bookings` |

---

## 2. Six-Point Dataset Quality Checklist Audit

### Check 1: Source & Scope
* **Status:** Passed.
* **Evidence:** Peer-reviewed hotel PMS dataset (*Hotel Booking Demand*, Nuno Antonio, Ana de Almeida, & Luis Nunes, *Data in Brief*, 2019), distributed on Kaggle under **CC BY 4.0**. Covers 26 months of scheduled arrivals (July 2015–August 2017) across two Portuguese properties (City Hotel and Resort Hotel). Zero synthetic records were generated.

### Check 2: Meaning & Types
* **Status:** Passed after standardization.
* **Issues Found & Resolved:**
  * Separate arrival date columns (`arrival_date_year`, `arrival_date_month`, `arrival_date_day_of_month`) combined into native UTC BSON `ISODate` (`stay.arrival_date`).
  * `children`: **4** missing (`NaN`) values imputed to `0` and cast to `int`.
  * `country`: **488** missing values labeled `"Unknown"` rather than dropped, preserving commercial totals.
  * `market_segment`: **2** literal `"Undefined"` strings standardized to BSON `null` (transparently excluded in segment-level queries).
  * `distribution_channel`: **5** literal `"Undefined"` strings standardized to BSON `null`.
  * `meal`: **1,169** literal `"Undefined"` strings standardized to `"SC"` (Self-Catering / no meal package), following the original source paper's codebook.

### Check 3: Uniqueness & Relationships
* **Status:** Investigated and documented.
* **Finding:** Exact-row duplicate check across all 32 raw columns detected **31,994** identical rows.
* **Action Taken — RETAINED (Not Blindly Deleted):** The anonymized PMS export contains no natural `booking_id`. In real hotel operations, tour groups, corporate blocks, and travel agencies routinely book multiple identical rooms for the same arrival date and rate, generating identical rows. Blindly deduplicating without a primary key would artificially destroy legitimate room demand and understate group cancellation losses. A deterministic surrogate key (`BK_000001` to `BK_119208`) was assigned post-cleaning, and each reservation was structured into four embedded 1-to-1 sub-documents (`booking_status`, `stay`, `guests`, `commercial`).

### Check 4: Validity & Plausibility (Outlier Investigation)
* **Status:** Passed via targeted removal and transparent flagging.
* **Removed (182 rows):** 180 zero-guest rows, 1 negative ADR row (-€6.38), and 1 extreme entry error (€5,400/night).
* **Retained & Flagged (Not Blindly Deleted):**
  * **1,810** rows with `adr == 0` were **retained** and flagged (`commercial.is_zero_adr = true`) because hotels legitimately record complimentary, loyalty-redemption, or house-use stays.
  * **645** rows with `total_nights == 0` were **retained** and flagged (`stay.is_zero_night = true`) representing day-use or same-day check-in/out records.
  * Both flags are explicitly filtered inside the MongoDB `$match` stages of Problems 1 and 2 (`1,812` total non-paid/null-segment records excluded, leaving **117,396** paid commercial bookings).

### Check 5: Cleaning Trail & Reconciliation Against MongoDB Atlas
Verified via `python assignment2/scripts/02_reconcile.py` (`outputs/reconciliation_report.json`):

| Reconciliation Metric | Cleaned CSV (`pandas`) | MongoDB Atlas (`bookings`) | Exact Match? |
|---|---:|---:|:---:|
| Total Document Count | 119,208 | 119,208 | **TRUE** |
| Total Gross Booking Value (EUR) | 42,708,813.15 | 42,708,813.15 | **TRUE** |
| Total Canceled Bookings (`is_canceled = true`) | 44,198 | 44,198 | **TRUE** |
| Total Completed Check-Outs (`Check-Out`) | 75,010 | 75,010 | **TRUE** |

### Check 6: Fitness for the Business Questions
* **Problem 1 Fitness:** Fully supported by `commercial.market_segment`, `stay.lead_time_days`, `booking_status.is_canceled`, `booking_status.deposit_type`, and `commercial.booking_value_eur`. Internal `$facet` split reconciles 100% (`117,240` ranked + `156` excluded below floor = `117,396` analyzed paid bookings).
* **Problem 2 Fitness:** Fully supported by `booking_status.reservation_status`, `guests.is_repeated_guest`, `commercial.market_segment`, `commercial.adr_eur`, and `stay.total_nights`. Internal reconciliation across macro and cohort aggregations matches 100% (`73,388` completed paid stays).
* **Material Limitation:** Revenue reflects **gross room revenue only** (`ADR x Nights`), excluding OTA commissions (typically 15–25%), variable housekeeping costs, and ancillary F&B/spa spend. All findings therefore measure gross top-line room revenue rather than net contribution margin.