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

## 5. Pillow vs. Other Image Libraries
- **Chosen:** Pillow (`PIL`) installed from Linux `manylinux2014_x86_64` wheels for Lambda Python 3.12.
- **Why:** De facto standard Python imaging library, supports JPEG/PNG validation, EXIF orientation correction (`ImageOps.exif_transpose`), aspect-ratio resizing (`thumbnail`), transparency handling, and decompression-bomb limits.
- **Alternatives Considered:** OpenCV, ImageMagick, or external resizing SaaS.
- **Why Rejected:** OpenCV is very large for Lambda packages; ImageMagick adds system binaries and security surface; external SaaS adds network hops and costs.

## 6. Single Private S3 Bucket vs. Multiple Buckets
- **Chosen:** One private S3 bucket with prefix separation:
  `sessions/<sha256-session-hash>/originals/<image_id>`
  `sessions/<sha256-session-hash>/thumbnails/<image_id>`
- **Why:** Simpler Terraform, simpler IAM policy, and fewer resources to manage.
- **Alternatives Considered:** Separate buckets for originals and thumbnails.
- **Why Rejected:** Unnecessary duplication for a single service with the same privacy and lifecycle requirements.

## 7. UUID Image Identifiers
- **Chosen:** Random UUID v4 strings (`uuid.uuid4()`) validated on every retrieval request.
- **Why:** Prevents filename collisions, avoids exposing user filenames, eliminates path traversal risk, and keeps S3 keys uniform and predictable.

## 8. Anonymous Sessions vs. Full Login / JWT / DynamoDB
- **Chosen:** Stateless HMAC-SHA256 signed cookies with a SHA-256 hash of the `session_id` used as the S3 key prefix—no database, no user registration, no passwords, no JWT.
- **Why:** The assignment does not ask for user accounts or login. A signed cookie + hashed S3 prefix achieves session-scoped ownership with zero extra AWS services to provision or pay for.
- **Alternatives Considered:** Cognito/custom registration + login + JWT + DynamoDB metadata table.
- **Why Rejected:** Overengineering for a 6–8 hour challenge; adds cost, state management, password security liability, and extra Terraform complexity.

## 9. Upload Size, Thumbnail Size, and Retention Assumptions
- **Upload Limit:** `3 MiB` max per image, `25 MP` max pixels, `10,000 px` max dimension. Chosen to comfortably handle typical JPEG/PNG uploads while staying well below API Gateway REST API's 10 MB payload limit (accounting for ~33% base64 encoding overhead) and protecting Lambda memory from decompression bombs.
- **Thumbnail Size:** Max `300 × 300` pixels, aspect ratio preserved, no upscaling, JPEG quality 85, PNG optimized with alpha preserved.
- **Retention:** `30 days` via S3 lifecycle rule (`expiration.days = 30`) on the `sessions/` prefix to keep storage costs predictable and bounded. Clearly documented as an assumption—it is not mandated by the assignment.

## 10. IAM Least Privilege & Error Handling
- **IAM:** Lambda execution role only allows `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` on `${bucket_arn}/sessions/*` and `logs:CreateLogStream`, `logs:PutLogEvents` on its own log group.
- **Partial Failures:** If storing the original image succeeds but storing the thumbnail fails, `s3_service.py` deletes the orphaned original as best-effort cleanup before returning HTTP 500.
- **Safe Errors:** Public responses never expose internal stack traces, S3 keys, cookies, or environment secrets.

## 11. How the Design Would Change at Larger Scale
- **For much larger files (e.g., 50–500 MB):** API Gateway's 10 MB payload limit would block direct uploads. Switch to **presigned S3 PUT URLs** for direct browser-to-S3 upload, validate/thumbnail asynchronously via **S3 Event Notifications → SQS → Lambda**, and store processing status in DynamoDB.
- **For millions of uploads/day:** Add **CloudFront** in front of API Gateway with signed cookies (much cheaper egress & lower latency), consider **HTTP API (v2)** for lower per-request API Gateway cost, use **DynamoDB** for searchable metadata/ownership if users need cross-device galleries, and add **dead-letter queues (DLQs)**, alarms, and structured tracing (AWS X-Ray).
