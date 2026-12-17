# BDMA Assignment 2 — Hotel Revenue Leakage & Realized Yield Analysis (MongoDB)

* **Student Name:** Kartik Mathur
* **Roll Number:** 075082
* **Course:** Big Data Management & Analytics (PGDM BDA, 2026–2028)
* **Database:** MongoDB Atlas (`bdma_assignment2.bookings`)
* **Dataset:** Hotel Booking Demand (Antonio, de Almeida, & Nunes, 2019 — Kaggle, CC BY 4.0)

---

## Executive Summary

Across **117,396 valid paid commercial reservations** (€42.71M gross booked room revenue across 26 months), **37.49% of bookings** and **39.15% of gross booked revenue (€16.72M)** are lost to cancellations and no-shows. Using multi-stage MongoDB aggregation pipelines with explicit volume floors and null-handling audits, this analysis uncovers two high-impact commercial decisions:

1. **Tighten prepayment/hold rules on long-lead Online TA bookings (>30 days):** Just three `Online TA` lead-time windows (`31–90`, `91–180`, and `181+ days`) generate **€8.48M in canceled revenue—50.70% of total hotel-wide revenue leakage**—while requiring non-refundable deposits on **less than 0.20%** of reservations. Pilot-testing tiered credit-card holds or early-bird prepayments on these three windows targets **€0.59M–€0.98M in annualized gross revenue recovery** (assuming a 15%–25% leakage reduction).
2. **Re-anchor commercial KPIs on Expected Realized Yield and shift mix toward Direct bookings:** Naive averaging across all bookings overstates `Online TA` value by **€182.35/booking** (€426.73 naive vs. €244.38 expected realized). Once adjusted for actual check-out conversion (**84.60% Direct** vs. **63.06% Online TA**), **`Direct` outperforms `Online TA` by +€87.13 (+35.65%) in expected realized room revenue per booking attempt**—before factoring in OTA commission savings. Furthermore, **Repeat Guests** deliver **51.04% lower single-stay value** (€176.74 vs. €360.99) primarily because **49.2% of repeat stays** are short negotiated Corporate trips (`1.63 nights` at `€64.35` ADR), requiring separate retention strategies for Corporate frequency vs. Leisure length-of-stay.

---

## 1. Repository Structure & Reproduction Order

```text
bdma-075082/
├── .gitignore                          # Excludes .env and raw CSV files
└── assignment2/
    ├── README.md                       # Problem statements, findings, recommendations & limitations
    ├── data/
    │   ├── data_dictionary.md          # Source, licence, schema justification & field dictionary
    │   └── cleaning_log.md             # 6-point quality audit & before/after reconciliation
    ├── scripts/
    │   ├── 01_clean_and_load.py        # Cleans CSV, models nested documents, loads & indexes Atlas
    │   ├── 02_reconcile.py             # Verifies 1:1 count and EUR totals against cleaned CSV
    │   ├── 03_problem1_query.py        # Problem 1 aggregation pipeline with volume floor & audit
    │   └── 04_problem2_query.py        # Problem 2 distortion diagnostic & loyalty yield pipelines
    └── outputs/
        ├── cleaning_report.json        # Machine-readable cleaning audit trail
        ├── reconciliation_report.json  # Proof of 100% CSV-to-MongoDB reconciliation
        ├── problem1_results.json       # Full ranked & excluded outputs for Problem 1
        └── problem2_results.json       # Full distortion & cohort outputs for Problem 2
```

### Setup & Execution Commands
1. Download `hotel_bookings.csv` from [Kaggle — Hotel Booking Demand](https://www.kaggle.com/datasets/jessemostipak/hotel-booking-demand) and place it in `assignment2/data/hotel_bookings.csv`.
2. Create a `.env` file in the repository root (never committed to Git):
   ```env
   MONGO_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority
   DB_NAME=bdma_assignment2
   COLLECTION_NAME=bookings
   ```
3. Install dependencies and execute scripts in order:
   ```bash
   pip install pandas pymongo python-dotenv certifi
   python assignment2/scripts/01_clean_and_load.py
   python assignment2/scripts/02_reconcile.py
   python assignment2/scripts/03_problem1_query.py
   python assignment2/scripts/04_problem2_query.py
   ```

---

## 2. Data Preparation, Schema Choice & Reconciliation Summary

* **Document Modeling (Embed vs. Reference):** Rather than flattening 32 columns or copying the course Uber schema, each reservation is modeled as one self-contained document with four 1-to-1 embedded sub-documents (`booking_status`, `stay`, `guests`, `commercial`). Because all queries evaluate status, timing, loyalty, and pricing together per booking—and no persistent `guest_id` exists in the anonymized export—embedding eliminates unnecessary `$lookup` joins while keeping documents compact (~1 KB). Full justification and field types are documented in [`data/data_dictionary.md`](data/data_dictionary.md).
* **Cleaning Highlights:** Out of `119,390` raw rows, only **182 strictly invalid rows** were removed (180 zero-guest records, 1 negative ADR of -€6.38, and 1 extreme €5,400/night entry error). Exact-row duplicates (`31,994`) were **retained** after investigation because multi-room group/agency blocks legitimately produce identical rows when no `booking_id` exists. Zero-ADR (`1,810`) and zero-night (`645`) rows were **retained and flagged** (`is_zero_adr`, `is_zero_night`) so analytical queries filter them transparently. Full audit trail: [`data/cleaning_log.md`](data/cleaning_log.md).
* **Reconciliation Proof (`outputs/reconciliation_report.json`):**

| Metric | Cleaned CSV (`pandas`) | MongoDB Atlas (`bookings`) | Status |
|---|---:|---:|:---:|
| Total Documents | 119,208 | 119,208 | **MATCH** |
| Total Gross Booking Value (EUR) | 42,708,813.15 | 42,708,813.15 | **MATCH** |
| Total Canceled Bookings | 44,198 | 44,198 | **MATCH** |
| Total Completed Check-Outs | 75,010 | 75,010 | **MATCH** |

---

## 3. Problem 1 — Cancellation Revenue Leakage by Channel & Lead Time

### Business Problem Framing
* **Stakeholder:** VP of Revenue Management
* **Decision:** Prioritize which **Market Segment × Lead-Time** cohorts require tightened prepayment rules, partial booking holds, or tiered cancellation windows to curb revenue leakage.
* **Population & Period:** All `117,396` paid commercial bookings with scheduled arrivals from July 2015 to August 2017 (excluding `1,812` complimentary `€0` ADR, zero-night, or `null`-segment records from the `119,208` clean database).
* **Metrics & Formulas:**
  * `Cancellation Rate (%) = (Canceled Bookings / Total Paid Bookings) × 100`
  * `Canceled Gross Revenue (EUR) = SUM(booking_value_eur where is_canceled = true)`
  * `Revenue Leakage (%) = (Canceled Gross Revenue / Gross Booked Revenue) × 100`
* **Required Fields:** `commercial.market_segment`, `commercial.is_zero_adr`, `stay.is_zero_night`, `stay.lead_time_days`, `booking_status.is_canceled`, `booking_status.deposit_type`, `commercial.booking_value_eur`, `commercial.adr_eur`.

### Pipeline Architecture & Guardrails (`scripts/03_problem1_query.py`)
1. **`$match` (Stage 1):** Filters out complimentary, zero-night, and `null`-segment documents *first* to reduce scan overhead and keep paid-rate denominators pure.
2. **`$addFields` (Stage 2):** Buckets `lead_time_days` into five actionable revenue-management windows (`0–7`, `8–30`, `31–90`, `91–180`, `181+ days`) and isolates `canceled_revenue_eur` and `is_non_refund`. 3. **`$group` (Stage 3):** Computes booking volume, cancellations, gross/canceled EUR, mean ADR, and non-refundable counts per `market_segment × lead_time_bucket`.
4. **`$facet` (Stage 4):** Enforces a **minimum volume floor of `>= 100` bookings** before ranking rates, while outputting excluded low-volume cells and a reconciliation summary (`117,240 ranked + 156 excluded = 117,396`, `internal_split_reconciles = true`). 5. **`$sort` (Stage 5):** Ranks cells by **materiality (`canceled_revenue_eur` descending)** rather than raw percentage alone.

### Key Results (Top 10 Leakage Segments — `outputs/problem1_results.json`)

| Rank | Market Segment | Lead-Time Window | Paid Bookings | Cancel Rate (%) | Gross Booked (EUR) | Canceled Revenue (EUR) | Leakage (%) | Non-Refund Share (%) |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 1 | **Online TA** | **91–180 days** | 13,215 | 44.67% | 6,730,376.11 | **3,180,935.09** | 47.26% | **0.08%** |
| 2 | **Online TA** | **31–90 days** | 16,389 | 39.79% | 7,057,310.36 | **2,968,543.65** | 42.06% | **0.00%** |
| 3 | **Online TA** | **181+ days** | 7,488 | 53.63% | 4,097,379.01 | **2,327,672.32** | 56.81% | **0.20%** |
| 4 | Online TA | 8–30 days | 10,851 | 32.21% | 4,081,261.66 | 1,497,195.03 | 36.68% | 0.02% |
| 5 | **Groups** | **181+ days** | 9,016 | **71.86%** | 2,037,011.96 | **1,336,419.11** | 65.61% | **56.27%** |
| 6 | Offline TA/TO | 181+ days | 7,160 | 46.28% | 2,621,437.16 | 966,442.34 | 36.87% | 33.10% |
| 7 | Offline TA/TO | 91–180 days | 6,516 | 38.52% | 2,651,458.64 | 853,092.90 | 32.17% | 24.57% |
| 8 | **Groups** | **91–180 days** | 4,498 | **64.18%** | 1,203,063.36 | **815,598.25** | 67.79% | **53.09%** |
| 9 | Groups | 31–90 days | 3,885 | 53.08% | 925,078.26 | 506,189.94 | 54.72% | 37.12% |
| 10 | Offline TA/TO | 31–90 days | 5,770 | 29.36% | 1,856,675.83 | 491,267.66 | 26.46% | 14.18% |
| — | **All Paid Bookings** | **All Windows** | **117,396** | **37.49%** | **42,708,765.15** | **16,721,789.12** | **39.15%** | — |

* **Volume Floor Protection Evidence:** Enforcing `>= 100` bookings excluded **7 small-sample cells** totaling just `156` bookings and `€14,873.99` in canceled revenue—most notably **`Corporate (181+ days)`**, which showed an alarming **48.94% cancellation rate** on only **47 bookings (€8,623)**. Without a volume floor, rate-only ranking would misdirect management attention away from multi-million-euro OTA windows.

### Business Meaning & Actionable Recommendation
* **Finding 1 (The Free-Option OTA Problem):** `Online TA` alone accounts for **€10.23M (61.16%)** of total canceled revenue, and just its top three long-lead buckets (`>30 days`: 37,092 bookings) represent **€8.48M (50.70% of all leakage)** at a **44.32%** blended cancellation rate—yet **99.8%+ of these bookings carry zero non-refundable deposit**. Guests effectively hold free call options on prime inventory months in advance and cancel whenever cheaper rates appear.
* **Finding 2 (The Groups Deposit Anomaly):** `Groups` booked `>30 days` out lose **€2.66M (15.90% of total leakage)** with extreme cancellation rates (**53.08%–71.86%**) *despite* `37.12%–56.27%` being tagged `Non Refund`. This strongly suggests that contracted non-refundable terms in group blocks are either not collected upfront in cash or are routinely rolled/forfeited without stopping inventory blockage.
* **Recommendation:**
  1. **Launch a tiered prepayment A/B test on `Online TA` bookings made >30 days before arrival:** Offer a 5%–8% Early-Bird discount on a non-refundable 1-night deposit tier alongside a higher-priced flexible rate, and require credit-card pre-authorization at T-30 days for flexible stays. Reducing canceled revenue in these three buckets by **15%–25%** translates to **€1.27M–€2.12M** over the 26-month window (**~€0.59M–€0.98M annualized gross room revenue** before rebooking displacement adjustments).
  2. **Audit cash-collection enforcement on `Groups` (`>90 days`)** before expanding non-refundable mandates, shifting from "on-paper" non-refundable flags to milestone cash deposits (e.g., 25% at booking, 50% at T-60 days) with automatic inventory release if unpaid.

### Limitations (Problem 1)
* **Association, not causation:** Longer lead times and zero-deposit policies are strongly associated with higher cancellations, but observational PMS logs cannot prove that adding deposits will reduce net revenue loss without reducing top-of-funnel booking conversion—hence the recommendation to run a controlled A/B test rather than a blind blanket rollout.
* **No rebooking / recapture tracking:** The dataset does not track whether a canceled room (especially one canceled 120 days early) was subsequently resold to another guest; true *net* revenue loss is therefore lower than gross canceled revenue.
* **Unobserved cash retention:** For `Non Refund` cancellations, the PMS logs `is_canceled = true` without recording whether the hotel successfully collected and retained the forfeited deposit.

---

## 4. Problem 2 — Realized Stay Yield & Measurement Distortion

### Business Problem Framing
* **Stakeholder:** Director of Commercial Strategy
* **Decision:** Reallocate commercial marketing and loyalty spend toward the segments and guest cohorts delivering the highest **expected realized stay value**, and standardize executive reporting to eliminate cancellation-induced average distortion.
* **Population & Period:**
  * *Pipeline 2A (Distortion Diagnostic):* All `117,396` paid bookings (`>= 100` completed check-outs per segment).
  * *Pipeline 2B (Realized Yield & Loyalty):* All `73,388` completed paid check-outs (`reservation_status = "Check-Out"`, `is_zero_adr = false`, `is_zero_night = false`), with a cohort volume floor of `>= 50` completed stays to retain valid Repeat Guest cohorts (which represent 3.74% of stays) while filtering single-digit noise.
* **Metrics & Formulas:**
  * `Naive Avg Booked Value = SUM(booking_value_eur) / Total Paid Bookings` *(distorted benchmark)*
  * `Avg Realized Value per Check-Out = SUM(realized_eur) / Completed Check-Outs` *(via intentional `null` skipping in `$avg`)*
  * `Expected Realized Value per Booking Attempt = SUM(realized_eur) / Total Paid Bookings` *(via explicit `0`-fill for canceled bookings)*
  * `Naive Overstatement (EUR) = Naive Avg Booked Value − Expected Realized Value per Booking Attempt`
* **Required Fields:** `booking_status.reservation_status`, `commercial.market_segment`, `commercial.booking_value_eur`, `commercial.adr_eur`, `commercial.room_type_changed`, `stay.total_nights`, `guests.is_repeated_guest`.

### Pipeline Architecture & Guardrails (`scripts/04_problem2_query.py`)
* **Preventing Silent `$avg` Distortion (Pipeline 2A):** MongoDB's `$avg` silently skips `null` values. Pipeline 2A makes denominator choice explicit by creating *two* parallel fields: `realized_rev_null_if_canceled` (denominator = completed check-outs) and `realized_rev_zero_if_canceled` (denominator = all paid booking attempts), contrasting both against naive booked value. * **Reconciliation Check (Pipeline 2B):** A `$facet` computes macro loyalty totals and granular `market_segment × guest_type` cohorts in a single pass, verifying `73,388 == 73,388` (`reconciles = true`).

### Key Results (`outputs/problem2_results.json`)

#### Table 2A: How Naive Averaging Distorts Channel Economics (Paid Bookings)

| Market Segment | Paid Bookings | Completed Check-Outs | Check-Out Conv. (%) | Total Realized (EUR) | Naive Avg All (EUR) | Avg per Check-Out (EUR) | **Expected Realized / Booking (EUR)** | Naive Overstatement (EUR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Online TA** | 56,089 | 35,370 | 63.06% | 13,707,139.09 | **426.73** | 387.54 | **244.38** | **+182.35** |
| Offline TA/TO | 23,884 | 15,614 | 65.37% | 5,659,291.94 | 341.08 | 362.45 | 236.95 | +104.13 |
| **Direct** | 12,361 | 10,458 | **84.60%** | 4,097,842.40 | 411.88 | 391.84 | **331.51** | +80.37 |
| **Groups** | 19,557 | 7,484 | **38.27%** | 1,869,129.52 | 238.77 | 249.75 | **95.57** | **+143.20** |
| Corporate | 5,211 | 4,224 | 81.06% | 577,892.19 | 148.58 | 136.81 | 110.90 | +37.69 |
| Aviation | 231 | 180 | 77.92% | 70,868.36 | 378.56 | 393.71 | 306.79 | +71.77 |

#### Table 2B: Repeat vs. First-Time Guests on Completed Paid Stays (`73,388` Stays, `€25.99M` Realized)

| Guest Cohort (Macro) | Completed Stays | Share of Stays | Total Realized (EUR) | Avg Stay Value (EUR) | Avg ADR (EUR) | Avg Nights |
|---|---:|---:|---:|---:|---:|---:|
| **First-Time Guest** | 70,646 | 96.26% | 25,502,366.63 | **360.99** | 103.46 | 3.49 |
| **Repeat Guest** | 2,742 | 3.74% | 484,609.40 | **176.74** | 74.68 | 2.08 |

*Selected Ranked Cohorts (`>= 50` Stays):*
* **Direct — First-Time:** 9,805 stays | **€398.91**/stay (€117.96 ADR × 3.15 nights)
* **Online TA — First-Time:** 34,929 stays | **€389.87**/stay (€115.39 ADR × 3.37 nights)
* **Direct — Repeat:** 653 stays | **€285.63**/stay (€89.21 ADR × 2.61 nights)
* **Online TA — Repeat:** 441 stays | **€202.95**/stay (€84.74 ADR × 2.13 nights)
* **Corporate — Repeat:** 1,350 stays (**49.2% of all repeat stays**) | **€103.50**/stay (€64.35 ADR × 1.63 nights)
* *Excluded Below Floor (`< 50` stays):* `Groups — Repeat Guest` (38 stays) and `Complementary — Repeat Guest` (5 stays).

### Business Meaning & Actionable Recommendation
* **Finding 1 (Channel Re-Ranking Under Correct Denominators):** On naive booked averages, `Online TA` (€426.73) appears more valuable than `Direct` (€411.88). Correcting for cancellations flips the ranking decisively: **`Direct` delivers €331.51 per booking attempt vs. €244.38 for `Online TA` (+€87.13 or +35.65% higher expected realized yield)**—and that advantage widens further once 15%–25% OTA commission fees are deducted. Meanwhile, `Online TA`'s canceled bookings also have *higher* average value than its completed stays (€426.73 all vs. €387.54 check-out), indicating that higher-ticket OTA stays are disproportionately prone to cancellation.
* **Finding 2 (Deconstructing the Repeat-Guest Paradox):** Repeat guests appear 51.04% less valuable per stay (€176.74 vs. €360.99) due to two distinct mechanisms: (a) **segment mix shift**, since nearly half of repeat stays (`1,350 / 2,742`) are short negotiated Corporate trips (`1.63 nights` at `€64.35`), and (b) **shorter stays even within Direct and Online TA** (`2.61` and `2.13` nights vs. `3.15` and `3.37` for first-time guests). Notice also that `441` repeat guests still booked through `Online TA`—meaning the hotel paid third-party acquisition commissions on customers it already knew.
* **Recommendation:**
  1. **Replace naive booked-value reporting with Expected Realized Value per Booking Attempt** on commercial dashboards so channel budgets stop over-crediting high-cancellation `Online TA` and `Groups` funnels.
  2. **Deploy a "Book Direct Next Time" check-out conversion program** targeting the `34,929` First-Time `Online TA` check-outs (plus recapturing the `441` Repeat `Online TA` guests) with modest direct-only perks (e.g., guaranteed late check-out or complimentary breakfast). Shifting just **10% of `Online TA` paid volume (~5,609 bookings)** into `Direct` performance lifts gross realized revenue by **~€489K** over a 26-month cycle—before commission savings.
  3. **Stop measuring Corporate repeat guests on single-stay ticket size;** evaluate them on annual room-night volume and renegotiate tiered corporate rate floors tied to annual night commitments.

### Limitations (Problem 2)
* **Per-Stay Yield ≠ Customer Lifetime Value (CLV):** Because the dataset lacks a persistent `guest_id`, we cannot aggregate multiple stays by the same repeat guest. A Corporate repeat guest paying €103.50 six times a year yields €621/year—potentially exceeding a one-off €390 leisure guest—so low per-stay value must not be misread as low lifetime value.
* **Missing Acquisition & Commission Costs:** Net contribution margin cannot be calculated because OTA commission rates, Direct PPC/marketing costs, and property-level operating expenses are absent from the PMS data.
* **Property Mix Confounding:** Both Lisbon (`City Hotel`) and Algarve (`Resort Hotel`) are pooled together; seasonal and length-of-stay differences between urban business travel and coastal resort holidays partly explain segment-level ADR and night variations.

---

## 5. AI Assistance Disclosure

AI assistant (Gemini) was used to help refine business problem framing, structure MongoDB aggregation pipeline stages, and organize documentation templates. All data cleaning, MongoDB Atlas loading, reconciliation checks, query executions, and numerical verifications were performed independently by the author (`075082`), who takes full responsibility for every figure and recommendation in this submission.