# SnapShare — Serverless Image Upload Service

SnapShare is a serverless image upload backend built on AWS (**API Gateway**, **Lambda**, **S3**, **IAM**, **CloudWatch Logs**), provisioned entirely with **Terraform**, and runnable locally in one command using **Docker Compose** and **LocalStack**.

Users upload a JPEG or PNG image (max 3 MiB), the backend validates the image bytes, generates a `300×300` max aspect-ratio-preserving thumbnail using **Pillow**, stores both objects inside a **private S3 bucket**, and returns **session-protected API links** for both the original and the thumbnail.

---

## Key Features

- **100% serverless architecture:** Native Python AWS Lambda handler behind API Gateway REST API (`AWS_PROXY`).
- **Private by default (no bearer URLs):** Uploaded images are never publicly readable and do **not** use shareable S3 presigned download URLs. Instead, every upload establishes or reuses a signed `HttpOnly` anonymous session cookie (`SameSite=Strict`, server-side expiration). Copying a link into another browser or incognito window is denied (`401`/`404`).
- **No unnecessary database or login system:** Ownership is enforced using a one-way `SHA-256` hash of the random session ID inside the S3 prefix (`sessions/<session_hash>/...`). Raw session tokens are never stored in S3 or logged.
- **Image validation & safety:** Rejects empty payloads (`400`), corrupted images (`400`), unsupported formats (`415`), oversized uploads over 3 MiB (`413`), and excessive pixel dimensions / decompression bombs (`400`). Preserves original bytes verbatim, handles EXIF orientation, and keeps PNG transparency.
- **Infrastructure as Code:** Every cloud resource is defined in Terraform (`infrastructure/`).
- **One-command local startup:** `.\start.ps1` boots LocalStack, packages Lambda with Linux-compatible Pillow wheels, runs Terraform, checks `/health`, and prints all URLs.
- **Real-AWS ready:** Default configuration targets LocalStack (`http://localhost:4566`); setting `local_endpoint = null` and an AWS profile deploys the exact same code and Terraform to real AWS.
- **Built-in lightweight browser demo:** Open the deployed root URL (`GET /`) in a browser to upload an image and preview both session-protected links in the same cookie jar.

---

## Architecture

```mermaid
flowchart LR
    Client["Client (Browser / Postman / curl)"]
    APIGW["API Gateway REST API (AWS_PROXY)"]
    Lambda["Python 3.12 Lambda (handler.py)"]
    Pillow["Pillow Validation & Thumbnailing"]
    S3["Private S3 Bucket (Block Public Access + 30d Lifecycle)"]
    CW["CloudWatch Logs (14d retention)"]

    Client -->|"POST /upload (binary JPEG/PNG)"| APIGW
    Client -->|"GET /images/{id}/{variant} + Cookie"| APIGW
    APIGW --> Lambda
    Lambda --> Pillow
    Lambda -->|"PutObject / GetObject / DeleteObject"| S3
    Lambda --> CW
```

### Request Lifecycle
1. **Upload (`POST /upload`)**
   - API Gateway base64-encodes the binary image body and invokes Lambda.
   - Lambda validates the actual bytes with Pillow (≤ 3 MiB, JPEG/PNG, ≤ 25 MP), generates a UUID, and builds a ≤ 300×300 thumbnail.
   - Lambda verifies an existing `snapshare_session` cookie (reusing it if valid) or creates a new random session ID signed with HMAC-SHA256.
   - Lambda uploads both `sessions/<sha256(session_id)>/originals/<uuid>` and `.../thumbnails/<uuid>` to private S3 (deleting the original if thumbnail upload fails).
   - Lambda returns `201 Created` with `Set-Cookie` and both protected URLs.
2. **Download (`GET /images/{image_id}/original` or `/thumbnail`)**
   - Lambda validates `image_id` (UUID) and `variant` (`original` | `thumbnail`).
   - Lambda verifies the `snapshare_session` cookie signature and server-side expiration (`401` if missing/invalid/expired).
   - Lambda fetches the object from `sessions/<sha256(session_id)>/<variant>s/<image_id>` (`404` if missing or owned by another session).
   - Lambda returns base64-encoded image bytes with `Content-Type`, `Cache-Control: private, no-store`, and `X-Content-Type-Options: nosniff`. API Gateway converts the response back to raw binary image bytes.

---

## Project Structure

```text
SnapShare/
├── src/
│   ├── handler.py            # API Gateway router, upload/download logic, optional demo HTML
│   ├── image_processor.py    # Pillow validation & thumbnail generation
│   ├── s3_service.py         # Boto3 S3 operations + partial failure cleanup
│   ├── session_service.py    # HMAC-SHA256 signed anonymous session cookies
│   └── requirements.txt      # Python dependencies
├── infrastructure/
│   ├── providers.tf          # AWS provider (LocalStack default, real-AWS configurable)
│   ├── variables.tf          # Input variables
│   ├── s3.tf                 # Private S3 bucket, Public Access Block, 30-day lifecycle
│   ├── iam.tf                # Least-privilege Lambda execution role & policy
│   ├── lambda.tf             # Lambda function + CloudWatch log group
│   ├── api_gateway.tf        # REST API, binary media types, routes, deployment, stage
│   ├── outputs.tf            # Bucket & API URL outputs
│   └── .terraform.lock.hcl   # Locked provider version
├── tests/
│   ├── test_image_processor.py
│   ├── test_session_access.py
│   ├── test_upload.py
│   └── test_integration.py   # Live LocalStack end-to-end tests
├── scripts/
│   ├── build_lambda.ps1      # Packages Linux x86_64 Lambda ZIP with Pillow
│   └── smoke_test.ps1        # Runs live end-to-end smoke test
├── docker-compose.yml        # LocalStack container config
├── start.ps1                 # One-command startup script (PowerShell 5.1+)
├── stop.ps1                  # Stops LocalStack safely without deleting state/files
├── .env.example              # Placeholder env config (copy to .env)
├── .gitignore
├── README.md
├── DECISIONS.md
├── AI_LOG.md
└── COST.md
```

---

## Prerequisites

- Windows 11 with **PowerShell 5.1**
- **Docker Desktop** (with WSL2 enabled on Windows)
- **Terraform** >= `1.5.0`
- **Python** >= `3.11` (with `pip`)
- Free **LocalStack** account (Hobby or Student plan) and auth token

---

## Fresh Clone & One-Command Startup

1. **Copy the environment template:**
   ```powershell
   Copy-Item .env.example .env
   ```
2. **Add your LocalStack auth token** to `.env`:
   ```env
   LOCALSTACK_AUTH_TOKEN=ls-xxxxxxxxxxxxxxxxxxxx
   ```
   *(Never commit `.env` to Git.)*
3. **Start everything with one command:**
   ```powershell
   .\start.ps1
   ```
   This script automatically:
   - Checks `docker`, `terraform`, `python`, and `.env`
   - Starts LocalStack and waits until it is healthy
   - Builds `build/lambda.zip` using Linux `manylinux2014_x86_64` Pillow wheels
   - Runs `terraform init`, `validate`, `plan`, and `apply` against LocalStack
   - Verifies `GET /health` and prints the live URLs

4. **Stop LocalStack when done:**
   ```powershell
   .\stop.ps1
   ```
   *(Note: LocalStack Hobby plan does not persist emulated AWS resources across container restarts. Running `.\start.ps1` again re-provisions everything.)*

---

## API Documentation

### `GET /`
Serves the lightweight HTML demo page for uploading and previewing images in the same browser session.

### `GET /health`
Returns `200 OK`:
```json
{ "status": "ok", "service": "snapshare" }
```

### `POST /upload`
Upload a raw binary JPEG or PNG image (max **3 MiB**).
- **Headers:** `Content-Type: image/jpeg` or `Content-Type: image/png`
- **Body:** raw image binary bytes
- **Success (`201 Created`):** Sets `snapshare_session` cookie (`HttpOnly; SameSite=Strict; Path=/; Max-Age=86400`) and returns:
```json
{
  "message": "Image uploaded successfully",
  "image_id": "550e8400-e29b-41d4-a716-446655440000",
  "original_url": "http://<api-id>.execute-api.localhost.localstack.cloud:4566/dev/images/<uuid>/original",
  "thumbnail_url": "http://<api-id>.execute-api.localhost.localstack.cloud:4566/dev/images/<uuid>/thumbnail",
  "original_width": 1920,
  "original_height": 1080,
  "thumbnail_width": 300,
  "thumbnail_height": 169
}
```
- **Error codes:** `400` (empty/corrupted/excessive dimensions), `413` (> 3 MiB), `415` (unsupported format), `500` (internal/storage error).

### `GET /images/{image_id}/original` & `GET /images/{image_id}/thumbnail`
Returns the raw image bytes with `Cache-Control: private, no-store` if the caller presents the valid uploader session cookie.
- `400`: invalid UUID format
- `401`: missing, forged, or expired session cookie
- `404`: image not found or belongs to a different session

---

## Testing

### Unit Tests (no LocalStack required)
```powershell
python -m pip install boto3 pytest pillow requests
python -m pytest tests/ -k "not integration" -v
```

### End-to-End Integration Smoke Test (requires `.\start.ps1`)
```powershell
.\scripts\smoke_test.ps1
```
Verifies live health check, upload + cookie capture, original byte match, thumbnail dimensions (≤ 300×300), missing-cookie denial (`401`), cross-session denial (`404`), and direct anonymous S3 probe.

### Testing with Postman
1. **Upload:**
   - Method: `POST`
   - URL: `<upload_endpoint>` printed by `.\start.ps1`
   - Header: `Content-Type: image/jpeg` (or `image/png`)
   - Body: **binary** → select a JPEG or PNG file
   - Send → confirm `201 Created` and check the **Cookies** tab for `snapshare_session`.
2. **Retrieve Original & Thumbnail:**
   - `GET` the returned `original_url` and `thumbnail_url` inside the **same Postman client** (Postman automatically sends the cookie).
3. **Verify Privacy:**
   - Copy `original_url` into a Chrome incognito window (no cookie) → confirm `401 Unauthorized`.

*(Postman and Chrome use separate cookie jars, so to preview protected links in Chrome use the built-in browser demo page at the `demo_url` printed by `.\start.ps1`.)*

---

## Security & Real-AWS Notes

- **Private S3 bucket:** All 4 `aws_s3_bucket_public_access_block` settings are enabled.
- **No secrets in Git:** `.env`, `.local_session_secret`, Terraform state, and sample images are gitignored.
- **Cookie `Secure` flag:** Explicitly `false` for local HTTP LocalStack; defaults to `true` for real AWS HTTPS (`session_cookie_secure = true`).
- **Session secret rotation:** Passed via `TF_VAR_session_secret` (never hardcoded). On real AWS, manage it via AWS Secrets Manager / SSM Parameter Store. Rotating it invalidates existing active sessions.
- **LocalStack limitations:** LocalStack Hobby does not persist resources across restarts and may not enforce every IAM policy or S3 Public Access Block check identically to real AWS. Always verify IAM and S3 permissions when deploying to real AWS.

### Deploying to Real AWS (Reference Only — Not Executed Here)
```powershell
$env:TF_VAR_session_secret = "<strong-random-secret>"
cd infrastructure
terraform apply `
  -var="local_endpoint=null" `
  -var="aws_profile=<your-aws-profile>" `
  -var="session_cookie_secure=true"
```

---

## Additional Documentation

- [DECISIONS.md](DECISIONS.md) — Architecture choices, alternatives, trade-offs, and assumptions.
- [AI_LOG.md](AI_LOG.md) — Real prompts used, AI suggestions that were changed, and debugging notes.
- [COST.md](COST.md) — Monthly AWS cost breakdown at 1,000 uploads/day (`us-east-1`).
