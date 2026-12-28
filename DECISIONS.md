# Architecture & Design Decisions

This document records the major technical choices for **SnapShare**, the alternatives considered, why they were rejected, the trade-offs accepted, and the assumptions made.

---

## 1. Python vs. Other Languages
- **Chosen:** Python 3.12 (Lambda runtime)
- **Why:** Python has mature, first-class support in AWS Lambda, simple syntax for backend logic, built-in `secrets`, `hmac`, `hashlib`, and `uuid` modules, and excellent image processing via Pillow. It is also the language I know best and can explain most clearly in an interview.
- **Alternatives Considered:** Node.js (TypeScript) and Go.
- **Why Rejected:** Node.js would add a separate npm toolchain and extra dependencies (`sharp`), and Go would require cross-compiling and steeper boilerplate for a small 6–8 hour assignment.
- **Trade-offs:** Slightly slower cold starts than Go, but fast enough for synchronous 3 MiB image uploads.

## 2. AWS Lambda vs. Traditional Web Server
- **Chosen:** Native AWS Lambda handler (`src/handler.py`) invoked by API Gateway.
- **Why:** True serverless architecture—scales to zero when idle, costs nothing without traffic, removes server patching, and matches the assignment goal.
- **Alternatives Considered:** FastAPI/Flask on EC2, ECS Fargate, or a continuously running container.
- **Why Rejected:** A running server incurs fixed monthly costs even at low traffic and violates the serverless spirit of the challenge.
- **Trade-offs:** Cold starts (typically a few hundred milliseconds) and request size/timeout limits.

## 3. Amazon S3 vs. Databases for Image Storage
- **Chosen:** Private Amazon S3 bucket (`snapshare-images-<unique>`).
- **Why:** S3 is purpose-built for binary object storage, highly durable, cheap (~$0.023/GB-month in `us-east-1`), and supports lifecycle policies for automatic retention cleanup.
- **Alternatives Considered:** Storing images as BLOBs in DynamoDB, PostgreSQL, or EFS.
- **Why Rejected:** DynamoDB caps item sizes at 400 KiB; relational databases are expensive and unnecessary for static image bytes; EFS adds networking and cost overhead.

## 4. Terraform vs. SAM, CDK, and CloudFormation
- **Chosen:** Terraform (`infrastructure/*.tf`).
- **Why:** Widely used across cloud teams, declarative HCL syntax is easy to read, supports LocalStack cleanly via provider endpoint overrides, and was already initialized in this project.
- **Alternatives Considered:** AWS SAM, AWS CDK, CloudFormation.
- **Why Rejected:** SAM/CloudFormation are AWS-only and verbose; CDK adds Node.js/synthesis complexity for a small stack.

## 5. LocalStack vs. Real AWS Development
- **Chosen:** LocalStack running via Docker Compose (`http://localhost:4566`).
- **Why:** Zero AWS bill, no credit card required, fast local feedback loop, and matches the company challenge rules.
- **Trade-offs:** Local emulators do not always enforce every AWS behavior identically (for example, IAM policies, S3 Block Public Access, and persistence settings on Hobby plans).

## 6. API Gateway REST API (v1) vs. HTTP API (v2)
- **Chosen:** API Gateway REST API (v1) with `AWS_PROXY` integration and explicit `binary_media_types`.
- **Why:** Broadly supported across LocalStack plans and real AWS, handles binary image uploads/downloads and `Set-Cookie` headers reliably, and is well documented.
- **Alternatives Considered:** API Gateway HTTP API (v2) and Lambda Function URLs.
- **Why Rejected:** HTTP API v2 binary/cookie behavior can differ across emulator editions, and Lambda Function URLs bypass API Gateway routing and binary media-type handling.
- **Trade-offs:** REST API v1 is slightly more expensive per million requests than HTTP API v2 on real AWS (~$3.50 vs ~$1.00 per million requests in `us-east-1`).

## 7. Synchronous vs. Asynchronous Processing
- **Chosen:** Synchronous processing inside a single Lambda function (`POST /upload` validates, creates the thumbnail, stores both objects, and returns both links immediately).
- **Why:** Simplest architecture for a graduate-level challenge; the caller immediately receives usable `original_url` and `thumbnail_url` links in one request with no polling needed.
- **Alternatives Considered:** S3 event-triggered Lambda, SQS queues, or Step Functions.
- **Why Rejected:** Asynchronous processing introduces eventual consistency (the thumbnail link might 404 right after upload), extra IAM permissions, and extra infrastructure complexity that the assignment does not require.
- **Trade-offs:** Upload latency includes thumbnail generation time (usually tens of milliseconds for images ≤ 3 MiB).

## 8. Pillow vs. Other Image Libraries
- **Chosen:** Pillow (`PIL`) installed from Linux `manylinux2014_x86_64` wheels for Lambda Python 3.12.
- **Why:** De facto standard Python imaging library, supports JPEG/PNG validation, EXIF orientation correction (`ImageOps.exif_transpose`), aspect-ratio resizing (`thumbnail`), transparency handling, and decompression-bomb limits.
- **Alternatives Considered:** OpenCV, ImageMagick, or external resizing SaaS.
- **Why Rejected:** OpenCV is very large for Lambda packages; ImageMagick adds system binaries and security surface; external SaaS adds network hops and costs.

## 9. Single Private S3 Bucket vs. Multiple Buckets
- **Chosen:** One private S3 bucket with prefix separation:
  `sessions/<sha256-session-hash>/originals/<image_id>`
  `sessions/<sha256-session-hash>/thumbnails/<image_id>`
- **Why:** Simpler Terraform, simpler IAM policy, and fewer resources to manage.
- **Alternatives Considered:** Separate buckets for originals and thumbnails.
- **Why Rejected:** Unnecessary duplication for a single service with the same privacy and lifecycle requirements.

## 10. UUID Image Identifiers
- **Chosen:** Random UUID v4 strings (`uuid.uuid4()`) validated on every retrieval request.
- **Why:** Prevents filename collisions, avoids exposing user filenames, eliminates path traversal risk, and keeps S3 keys uniform and predictable.

## 11. Session-Based Private Access vs. S3 Presigned URLs
- **Chosen:** Anonymous uploader-session-based access via an `HttpOnly`, `SameSite=Strict`, HMAC-SHA256-signed cookie, served through API Gateway + Lambda.
- **Why:** Standard S3 presigned URLs are **bearer links**—anyone who receives a copied URL can view the image until expiration. By routing reads through Lambda and checking the uploader's session cookie, simply sharing or pasting a URL into another browser or incognito window is denied (`401` without a cookie, `404` with a different session).
- **Alternatives Considered:** S3 presigned download URLs.
- **Why Rejected:** Fails the stricter privacy goal where a copied URL alone must not grant access.
- **Trade-offs & Honest Limitations:**
  - Read traffic passes through API Gateway and Lambda instead of directly from S3 (small added cost, documented in `COST.md`).
  - Session-based access identifies a *browser session*, not the permanent identity of a human user.
  - Losing or clearing the cookie removes access to previously uploaded images.
  - A stolen session cookie grants access until it expires (mitigated with `HttpOnly`, `SameSite=Strict`, `Secure` on HTTPS, and server-side TTL expiration).

## 12. Anonymous Sessions vs. Full Login / JWT / DynamoDB
- **Chosen:** Stateless HMAC-SHA256 signed cookies with a SHA-256 hash of the `session_id` used as the S3 key prefix—no database, no user registration, no passwords, no JWT.
- **Why:** The assignment does not ask for user accounts or login. A signed cookie + hashed S3 prefix achieves session-scoped ownership with zero extra AWS services to provision or pay for.
- **Alternatives Considered:** Cognito/custom registration + login + JWT + DynamoDB metadata table.
- **Why Rejected:** Overengineering for a 6–8 hour challenge; adds cost, state management, password security liability, and extra Terraform complexity.

## 13. Upload Size, Thumbnail Size, and Retention Assumptions
- **Upload Limit:** `3 MiB` max per image, `25 MP` max pixels, `10,000 px` max dimension. Chosen to comfortably handle typical JPEG/PNG uploads while staying well below API Gateway REST API's 10 MB payload limit (accounting for ~33% base64 encoding overhead) and protecting Lambda memory from decompression bombs.
- **Thumbnail Size:** Max `300 × 300` pixels, aspect ratio preserved, no upscaling, JPEG quality 85, PNG optimized with alpha preserved.
- **Retention:** `30 days` via S3 lifecycle rule (`expiration.days = 30`) on the `sessions/` prefix to keep storage costs predictable and bounded. Clearly documented as an assumption—it is not mandated by the assignment.

## 14. IAM Least Privilege & Error Handling
- **IAM:** Lambda execution role only allows `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` on `${bucket_arn}/sessions/*` and `logs:CreateLogStream`, `logs:PutLogEvents` on its own log group.
- **Partial Failures:** If storing the original image succeeds but storing the thumbnail fails, `s3_service.py` deletes the orphaned original as best-effort cleanup before returning HTTP 500.
- **Safe Errors:** Public responses never expose internal stack traces, S3 keys, cookies, or environment secrets.

## 15. How the Design Would Change at Larger Scale
- **For much larger files (e.g., 50–500 MB):** API Gateway's 10 MB payload limit would block direct uploads. Switch to **presigned S3 PUT URLs** for direct browser-to-S3 upload, validate/thumbnail asynchronously via **S3 Event Notifications → SQS → Lambda**, and store processing status in DynamoDB.
- **For millions of uploads/day:** Add **CloudFront** in front of API Gateway with signed cookies (much cheaper egress & lower latency), consider **HTTP API (v2)** for lower per-request API Gateway cost, use **DynamoDB** for searchable metadata/ownership if users need cross-device galleries, and add **dead-letter queues (DLQs)**, alarms, and structured tracing (AWS X-Ray).
