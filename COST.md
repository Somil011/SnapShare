# Monthly AWS Cost Estimate (`COST.md`)

**Target:** Under **$5.00 / month** on real AWS (`us-east-1`, US East N. Virginia).  
**Pricing Checked:** AWS published on-demand list pricing (`us-east-1`, without AWS Free Tier credits, unless noted below).

> **Official Pricing Sources:**
> - Amazon S3 Pricing: https://aws.amazon.com/s3/pricing/
> - AWS Lambda Pricing: https://aws.amazon.com/lambda/pricing/
> - Amazon API Gateway Pricing: https://aws.amazon.com/api-gateway/pricing/
> - Amazon CloudWatch Pricing: https://aws.amazon.com/cloudwatch/pricing/
> - AWS EC2 / Internet Data Transfer Out: https://aws.amazon.com/s3/pricing/

---

## 1. Workload Assumptions

| Parameter | Value | Notes |
|---|---|---|
| Region | `us-east-1` | Baseline region |
| Uploads per day | 1,000 | Given by assignment |
| Uploads per month (30 days) | 30,000 | `1,000 × 30` |
| Average original image size | 1 MiB | Conservative average (max allowed is 3 MiB) |
| Average thumbnail size | 50 KiB (0.049 MiB) | Typical 300×300 JPEG/PNG |
| Downloads per uploaded image | 1 original + 1 thumbnail | 60,000 protected GET requests/month |
| Total API requests/month | 90,000 | 30,000 `POST /upload` + 60,000 `GET /images/...` |
| Retention period | 30 days | Enforced by Terraform S3 lifecycle rule |
| Lambda memory / avg duration | 512 MB (0.5 GB) / 300 ms upload, 100 ms download | Conservative estimates including Pillow resize |
| CloudWatch Logs volume | ~0.1 GB/month | Short info/error logs, 14-day retention |

---

## 2. Per-Service Monthly Calculations (Without Free Tier)

### A. Amazon S3 Standard
- **Steady-state storage (30-day retention):**
  - `30,000 × (1 MiB + 0.05 MiB) = 31,500 MiB ≈ 30.76 GiB`
  - Rate: `$0.023 / GB-month` (first 50 TB)
  - Cost: `30.76 × $0.023 = $0.71`
- **PUT requests:**
  - `30,000 uploads × 2 objects (original + thumbnail) = 60,000 PUTs`
  - Rate: `$0.005 / 1,000 PUT requests`
  - Cost: `60 × $0.005 = $0.30`
- **GET requests (from Lambda):**
  - `60,000 GETs`
  - Rate: `$0.0004 / 1,000 GET requests`
  - Cost: `60 × $0.0004 = $0.02`
- **S3 Subtotal:** **`$1.03 / month`**

### B. AWS Lambda (x86_64, 512 MB = 0.5 GB)
- **Requests:**
  - `30,000 uploads + 60,000 downloads = 90,000 invocations`
  - Rate: `$0.20 / 1,000,000 requests`
  - Cost: `0.09 × $0.20 = $0.02`
- **Compute Duration (GB-seconds):**
  - Uploads: `30,000 × 0.3 s × 0.5 GB = 4,500 GB-s`
  - Downloads: `60,000 × 0.1 s × 0.5 GB = 3,000 GB-s`
  - Total: `7,500 GB-s`
  - Rate: `$0.0000166667 / GB-s`
  - Cost: `7,500 × $0.0000166667 = $0.13`
- **Lambda Subtotal:** **`$0.15 / month`**

### C. Amazon API Gateway (REST API v1)
- **Requests:**
  - `30,000 uploads + 60,000 protected downloads = 90,000 requests`
  - Rate: `$3.50 / 1,000,000 requests` (first 333M requests/month)
  - Cost: `0.09 × $3.50 = $0.32`
- **Data Transfer Out (Internet egress via API Gateway):**
  - Monthly egress from downloads: `30,000 × 1.05 MiB ≈ 30.76 GiB`
  - Under AWS's standard monthly **100 GB free internet data transfer out** across AWS services, this is **`$0.00`** at baseline traffic.
  - Without that 100 GB allowance (`$0.09 / GB` marginal rate): `30.76 × $0.09 = $2.77`.
- **API Gateway Subtotal (with standard 100 GB egress allowance):** **`$0.32 / month`**  
- **API Gateway Subtotal (strict marginal egress rate):** **`$3.09 / month`**

### D. Amazon CloudWatch Logs
- **Ingestion:** `~0.1 GB × $0.50 / GB = $0.05`
- **Storage (14-day retention):** negligible (`< $0.01`)
- **CloudWatch Subtotal:** **`$0.05 / month`**

---

## 3. Total Estimated Monthly Cost

| Scenario | S3 | Lambda | API Gateway (reqs) | Egress (~31 GB) | CloudWatch | **Total** |
|---|---:|---:|---:|---:|---:|---:|
| **Baseline (with standard 100 GB AWS egress allowance)** | $1.03 | $0.15 | $0.32 | $0.00 | $0.05 | **$1.55 / mo** |
| **Conservative (charging $0.09/GB egress)** | $1.03 | $0.15 | $0.32 | $2.77 | $0.05 | **$4.32 / mo** |
| **With AWS Free Tier (first 12 months)** | ~$0.80 | $0.00 | $0.00–$0.32 | $0.00 | $0.00 | **~$0.80–$1.12 / mo** |

Both the baseline (**$1.55/month**) and the conservative no-allowance estimate (**$4.32/month**) stay **under the $5.00/month target** even with session-protected downloads routed through API Gateway and Lambda.

> **Extra cost of session-protected downloads vs. S3 presigned URLs:**  
> Routing the 60,000 downloads through API Gateway + Lambda adds `~$0.21` in API Gateway requests + `~$0.06` in Lambda requests/duration = **`~$0.27/month`**, which is a small price for preventing copied-URL access.

---

## 4. What If Images Are Stored Indefinitely (No 30-Day Lifecycle)?

Without the 30-day S3 lifecycle rule, storage grows by **~30.76 GiB every month**:
- Month 1: `~$0.71` S3 storage
- Month 6: `~$4.25` S3 storage (approaches/exceeds $5/mo total)
- Month 12: `~$8.50` S3 storage (~$9.34+/mo total)

That is why configuring the 30-day lifecycle expiration in `infrastructure/s3.tf` keeps the cost bounded and predictable.

---

## 5. How Cost Changes With Higher Traffic

At **10× traffic (10,000 uploads/day, ~300k uploads/month, ~308 GB egress):**
- S3 storage (30-day retention): `~$7.08`
- S3 PUT/GET: `~$3.24`
- Lambda: `~$1.45`
- API Gateway REST API requests (900k): `~$3.15` (switching to HTTP API v2 would cut this to `~$0.90`)
- Data transfer out (~208 GB billable above 100 GB): `~$18.72`
- **Total: ~$34/month** (dominated by internet egress and S3 storage—adding CloudFront caching and S3 Intelligent-Tiering / shorter retention would help most).
