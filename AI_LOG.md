# AI Usage Log (`AI_LOG.md`)

As encouraged by the SnapShare challenge, I used AI tools as a pair programmer and architecture reviewer while keeping full ownership and understanding of every file in this repository.

---

## 1. Key Prompts Used

1. **Local environment setup:**  
   Asked AI to walk through Docker Desktop, WSL2, LocalStack (Hobby plan with auth token), AWS CLI dummy credentials, and initializing Terraform with a private S3 bucket.
2. **Backend architecture & privacy review:**  
   Asked AI to design the simplest serverless image upload and thumbnail service using native Python AWS Lambda, API Gateway, S3, and Terraform without unnecessary frameworks.
3. **Full project completion & testing:**  
   Provided the existing project files, Terraform state context, and company PDF requirements, and asked AI to implement the remaining Python modules, Terraform resources, packaging/startup scripts, pytest tests, and documentation.

---

## 2. AI Suggestions I Changed (and Why)

### Change 1: Replaced S3 Presigned Download URLs With Session-Protected API Links
- **What the AI initially recommended:** Returning time-limited S3 presigned GET URLs for the original image and thumbnail after upload.
- **Why I changed it:** S3 presigned URLs are **bearer links**—anyone who gets a copy of the URL can open the image until it expires. I wanted copied URLs opened in another browser or incognito window to be denied.
- **Final decision:** Route image downloads through API Gateway + Lambda (`GET /images/{image_id}/original` and `/thumbnail`), verifying an `HttpOnly`, HMAC-signed anonymous session cookie and fetching the object privately from S3.

### Change 2: Rejected JWT Authentication, User Registration, and DynamoDB
- **What the AI initially suggested:** Adding user signup/login, JWT tokens, and a DynamoDB table to track which user owns which image.
- **Why I changed it:** The assignment does not ask for user accounts or login, and adding DynamoDB + auth endpoints would overengineer a 6–8 hour graduate challenge.
- **Final decision:** Stateless HMAC-SHA256 signed anonymous session cookies with a one-way `SHA-256` hash of `session_id` used inside the S3 key prefix (`sessions/<session_hash>/...`). Zero extra databases, zero password storage, and full session-scoped privacy.

---

## 3. Implementation & Debugging Notes

*(Updated with real verification outcomes during local development and testing.)*

- **Cross-platform Lambda packaging on Windows:** Because Windows Pillow binaries cannot run on AWS Lambda (Linux), `scripts/build_lambda.ps1` downloads `manylinux2014_x86_64` wheels targeting Python 3.12 directly into `build/package/` before zipping. `boto3` is excluded from the ZIP because the Lambda Python 3.12 runtime already provides it.
- **LocalStack Hobby edition observations:** Checking `/_localstack/health` confirmed `persistence: disabled`, meaning emulated resources are cleared when the container restarts. `start.ps1` and `stop.ps1` document this explicitly and safely re-apply Terraform on startup.
- **No hardcoded `localhost` in Lambda:** Instead of hardcoding `localhost:4566` inside Python, `s3_service.py` reads `S3_ENDPOINT_URL` / `AWS_ENDPOINT_URL` only when present, and `handler.py` derives absolute response URLs from `PUBLIC_API_BASE_URL` or request headers + stage.
- **Bug caught during live integration testing (`binary_media_types`):** Initial live smoke test returned base64 text (`b'/9j/4AAQSkZ...'`) instead of raw JPEG bytes on `GET /images/{id}/original` because HTTP clients send `Accept: */*` by default. Adding `"*/*"` to `binary_media_types` in `infrastructure/api_gateway.tf` fixed it immediately so both API clients and browser `<img>` tags receive raw binary image bytes.
- **Unit test fix (`test_missing_secret_raises_config_error`):** The initial test expected `create_session()` to raise `SessionConfigError` when `SESSION_SECRET` was unset, whereas `sign_session()` is the function that reads the signing secret. Updated the test to call `sign_session(create_session())`.
- **Actual verification results:**
  - `python -m pytest tests/ -k "not integration" -v` → **23 passed**
  - `.\scripts\smoke_test.ps1` (live LocalStack API Gateway + Lambda + S3) → **2 passed**
  - First cold `.\start.ps1` run completed in **294.7 seconds (4m 55s)**, including pulling the Lambda Python 3.12 Docker image for the first time and creating all 24 Terraform resources.
