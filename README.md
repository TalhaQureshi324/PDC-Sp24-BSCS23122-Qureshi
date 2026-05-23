Muhammad Talha - BSCS23122

# StudySync Webhook Resilience Fix

This is the backend implementation for Assignment 4 (PDC), focusing on **Problem 2: Coordination**. It demonstrates a fault-tolerant webhook handler for Clerk subscription events using idempotency keys, retries, and a Dead Letter Queue.

## Repository Naming

`PDC-Sp24-BSCS23122-Qureshi`

## How to Run

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Start the FastAPI server:
   ```bash
   cd backend
   uvicorn main:app --reload --port 8000
   ```

3. Run the tests:
   ```bash
   cd backend
   pytest tests/ -v
   ```

4. Run the failure simulation script:
   ```bash
   python tests/test_webhook_dlq.py
   ```

## Architecture Overview

- **Idempotency:** Every incoming webhook is keyed by Clerk's `svix-id` header. Duplicate events are silently deduplicated.
- **At-Least-Once Delivery:** The endpoint returns `200 OK` immediately after persisting the event. A background processor handles the actual business logic asynchronously.
- **Retries:** Failed events are retried up to 3 times with exponential backoff.
- **Dead Letter Queue:** Events that exhaust retries are moved to the DLQ table for manual inspection.
- **Custom Header:** A FastAPI middleware injects `X-Student-ID: BSCS23122` into every response.
