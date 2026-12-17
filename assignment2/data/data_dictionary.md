# Data Dictionary & MongoDB Document Model — Assignment 2

## 1. Dataset Source, Licence & Scope
* **Dataset Name:** Hotel Booking Demand
* **Original Authors:** Nuno Antonio, Ana de Almeida, and Luis Nunes (*Data in Brief*, Vol. 22, Feb 2019)
* **Distribution Source:** Kaggle — `jessemostipak/hotel-booking-demand`
* **Licence / Permission:** Creative Commons Attribution 4.0 International (**CC BY 4.0**) — permits non-commercial and academic analysis with attribution. No personally identifiable information (PII) is present.
* **Observation Period:** Scheduled arrival dates from **July 1, 2015 to August 31, 2017** (26 months).
* **Geographic Coverage:** Two real hotel properties in Portugal — one **City Hotel** (Lisbon) and one **Resort Hotel** (Algarve).
* **Unit of Observation (Grain):** One MongoDB document represents **one hotel room reservation record** (whether ultimately checked out, canceled, or no-show).

---

## 2. MongoDB Schema Design: Why Embedded Sub-Documents (Not Normalized References)

Instead of importing the flat 32-column CSV as-is or copying a multi-collection schema from the course Uber dataset, each booking is modeled as a **single self-contained document with four embedded domain sub-documents** (`booking_status`, `stay`, `guests`, `commercial`):

1. **1-to-1 Co-Accessed Analytical Reads:** Both business problems evaluate booking outcomes (`booking_status`), timing (`stay`), guest loyalty (`guests`), and revenue (`commercial`) *together* per reservation. Embedding avoids expensive runtime `$lookup` joins across collections.
2. **No High-Cardinality Unbounded Arrays:** Each sub-document contains a fixed, small set of scalar fields (~1 KB per document), well below MongoDB's 16 MB BSON limit and free of unbounded array growth.
3. **Why Not Reference Customers or Hotels?** The source data is anonymized and contains no persistent `guest_id` (preventing a `customers` collection), and there are only two hotel labels (`City Hotel`, `Resort Hotel`), where embedding the string directly eliminates unnecessary joins.
4. **Indexing Strategy:** Two compound indexes were created directly for the assignment's access patterns:
   * `{ "commercial.market_segment": 1, "stay.lead_time_days": 1 }` (supports Problem 1 filtering/grouping)
   * `{ "booking_status.reservation_status": 1, "guests.is_repeated_guest": 1 }` (supports Problem 2 realized-yield queries)

### Sample Document (`bookings` collection)
```json
{
  "booking_id": "BK_000001",
  "hotel": "Resort Hotel",
  "booking_status": {
    "is_canceled": false,
    "reservation_status": "Check-Out",
    "reservation_status_date": "2015-07-02T00:00:00Z",
    "deposit_type": "No Deposit"
  },
  "stay": {
    "arrival_date": "2015-07-01T00:00:00Z",
    "arrival_year": 2015,
    "arrival_month": "July",
    "lead_time_days": 7,
    "weekend_nights": 0,
    "week_nights": 1,
    "total_nights": 1,
    "is_zero_night": false
  },
  "guests": {
    "adults": 1,
    "children": 0,
    "babies": 0,
    "total_guests": 1,
    "country": "GBR",
    "is_repeated_guest": false,
    "previous_cancellations": 0,
    "customer_type": "Transient"
  },
  "commercial": {
    "market_segment": "Direct",
    "distribution_channel": "Direct",
    "meal_plan": "BB",
    "reserved_room_type": "A",
    "assigned_room_type": "C",
    "room_type_changed": true,
    "adr_eur": 75.0,
    "booking_value_eur": 75.0,
    "is_zero_adr": false,
    "special_requests": 0
  }
}
```

---

## 3. Field-Level Data Dictionary

| MongoDB Field Path | BSON Type | Units / Format | Allowed Values / Range | Missing / Null Policy |
|---|---|---|---|---|
| `booking_id` | `string` | Surrogate key | `BK_000001` – `BK_119208` | Never null (assigned deterministically after cleaning) |
| `hotel` | `string` | Category | `City Hotel`, `Resort Hotel` | Never null |
| `booking_status.is_canceled` | `bool` | Binary flag | `true`, `false` | Never null (`true` covers both Canceled and No-Show) |
| `booking_status.reservation_status` | `string` | Category | `Check-Out`, `Canceled`, `No-Show` | Never null |
| `booking_status.reservation_status_date` | `ISODate` | UTC Date | 2014-10-17 to 2017-09-14 | Never null (date final status was recorded) |
| `booking_status.deposit_type` | `string` | Category | `No Deposit`, `Non Refund`, `Refundable` | Never null |
| `stay.arrival_date` | `ISODate` | UTC Date | 2015-07-01 to 2017-08-31 | Never null (constructed from year/month/day) |
| `stay.arrival_year` | `int` | Year | `2015`, `2016`, `2017` | Never null |
| `stay.arrival_month` | `string` | Month name | `January` – `December` | Never null |
| `stay.lead_time_days` | `int` | Days | `>= 0` | Never null (days between booking date and arrival) |
| `stay.weekend_nights` | `int` | Nights | `>= 0` (Sat/Sun nights) | Never null |
| `stay.week_nights` | `int` | Nights | `>= 0` (Mon–Fri nights) | Never null |
| `stay.total_nights` | `int` | Nights | `weekend_nights + week_nights` | Never null; `0` retained and flagged via `is_zero_night` |
| `stay.is_zero_night` | `bool` | Audit flag | `true`, `false` | Flags day-use / zero-night rows for transparent filtering |
| `guests.adults` | `int` | Count | `>= 0` | Never null |
| `guests.children` | `int` | Count | `>= 0` | 4 raw NaNs imputed to `0` |
| `guests.babies` | `int` | Count | `>= 0` | Never null |
| `guests.total_guests` | `int` | Count | `>= 1` after cleaning | Zero-guest rows removed during validation |
| `guests.country` | `string` | ISO 3166-3 | e.g., `PRT`, `GBR`, `FRA`, `Unknown` | Missing values explicitly labeled `"Unknown"` |
| `guests.is_repeated_guest` | `bool` | Binary flag | `true`, `false` | Never null |
| `guests.previous_cancellations` | `int` | Count | `>= 0` | Never null |
| `guests.customer_type` | `string` | Category | `Transient`, `Transient-Party`, `Contract`, `Group` | Never null |
| `commercial.market_segment` | `string` / `null` | Category | `Online TA`, `Offline TA/TO`, `Direct`, `Corporate`, `Groups`, `Complementary`, `Aviation` | Literal `"Undefined"` standardized to `null`; excluded in segment queries |
| `commercial.distribution_channel` | `string` / `null` | Category | `TA/TO`, `Direct`, `Corporate`, `GDS` | Literal `"Undefined"` standardized to `null` |
| `commercial.meal_plan` | `string` | Code | `BB`, `HB`, `FB`, `SC` | Literal `"Undefined"` mapped to `SC` (Self-Catering per source paper) |
| `commercial.reserved_room_type` | `string` | Anonymized code | Letters `A`–`P` | Never null |
| `commercial.assigned_room_type` | `string` | Anonymized code | Letters `A`–`P` | Never null |
| `commercial.room_type_changed` | `bool` | Derived flag | `reserved_room_type != assigned_room_type` | Indicates room upgrade or reassignment at check-in |
| `commercial.adr_eur` | `double` | EUR / night | `>= 0.00` (max ~510 EUR after removing 5,400 EUR error) | Never null; `0.00` retained and flagged via `is_zero_adr` |
| `commercial.booking_value_eur` | `double` | EUR | `round(adr_eur * total_nights, 2)` | Derived gross room revenue (excludes F&B/ancillaries) |
| `commercial.is_zero_adr` | `bool` | Audit flag | `true`, `false` | Flags complimentary / zero-rate stays for transparent filtering |
| `commercial.special_requests` | `int` | Count | `>= 0` | Never null |