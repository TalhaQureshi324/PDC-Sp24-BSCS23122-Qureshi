"""Generate the final 3-page PDF report for Parts 1 and 2."""

from fpdf import FPDF


class PDF(FPDF):
    def header(self):
        self.set_font("Arial", "B", 12)
        self.cell(0, 10, "StudySync Resilience Fix - Assignment 4 Report", ln=True, align="C")
        self.set_font("Arial", "", 10)
        self.cell(0, 6, "Muhammad Talha  |  BSCS23122  |  PDC-Sp24", ln=True, align="C")
        self.ln(2)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-15)
        self.set_font("Arial", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")

    def chapter_title(self, title):
        self.set_font("Arial", "B", 11)
        self.set_fill_color(230, 230, 230)
        self.cell(0, 8, title, ln=True, fill=True)
        self.ln(2)

    def body_text(self, text):
        self.set_font("Arial", "", 10)
        self.multi_cell(0, 4.5, text)
        self.ln(1)

    def bold_text(self, text):
        self.set_font("Arial", "B", 10)
        self.multi_cell(0, 4.5, text)
        self.ln(1)


pdf = PDF()
pdf.set_auto_page_break(auto=True, margin=12)
pdf.add_page()

# ------------------------------------------------------------------
# PART 1
# ------------------------------------------------------------------
pdf.chapter_title("Part 1: Analyze the Mess")

pdf.bold_text("1.1 Synchronization - The Lost Update Anomaly")
pdf.body_text(
    "StudySync allows multiple users to collaborate on shared documents. "
    "The current backend performs a naive read-modify-write cycle: the API reads the current row, "
    "applies the user's changes in Python memory, and writes the full row back. "
    "When two requests interleave - Request A reads, Request B reads, Request A writes, Request B writes - "
    "the second write simply overwrites the first. There is no row-level versioning or pessimistic locking, "
    "so the database cannot detect the collision. The result is silent data loss. "
    "This is the classic Lost Update anomaly caused by an unprotected read-modify-write race condition."
)

pdf.bold_text("1.2 Coordination - The Dropped Webhook")
pdf.body_text(
    "StudySync uses Clerk to manage authentication and billing. When a user cancels their premium plan, "
    "Clerk fires a user.subscription.deleted webhook to our backend. The naive handler updates the subscription "
    "row inline and returns 200 OK. If our network hiccups after Clerk sends the event but before our handler commits, "
    "or if our server crashes mid-transaction, the event is lost. Clerk may retry, but if the retry also fails, "
    "the user remains premium in our database while cancelled in Clerk. "
    "The root cause is the lack of an at-least-once delivery guarantee on our side: we do not persist the raw event "
    "before acknowledging it, and we have no idempotency or retry infrastructure."
)

pdf.bold_text("1.3 Fault Tolerance - The Cascading LLM Timeout")
pdf.body_text(
    "The backend calls an external LLM API synchronously inside the request path. When the LLM provider experiences degradation, "
    "the TCP connection hangs until the default 60-second timeout expires. Because FastAPI runs the endpoint in a thread pool by default, "
    "each hanging request consumes a worker thread. Under moderate load, all threads block, the thread pool saturates, "
    "and the entire application becomes unresponsive. This is a classic cascading failure: a dependency's slowness propagates into a total outage."
)

# ------------------------------------------------------------------
# PART 2
# ------------------------------------------------------------------
pdf.add_page()
pdf.chapter_title("Part 2: Design a Better System")

pdf.bold_text("2.1 Sync Fix - Optimistic Locking")
pdf.body_text(
    "Add an integer version column to the documents table. The client must include an If-Match header "
    "with the version it previously read. The UPDATE statement uses a WHERE version = :expected_version clause. "
    "If zero rows are updated, the database signals a collision and the API returns 409 Conflict. "
    "The client re-fetches the latest state, reapplies its changes, and retries. This is lightweight, lock-free, "
    "and scales better than pessimistic row locking because readers are never blocked."
)

pdf.bold_text("2.2 Coordination Fix - Fault-Tolerant Webhook Handler (Implemented)")
pdf.body_text(
    "Our design decouples acknowledgement from processing. The /webhooks/clerk endpoint extracts Clerk's svix-id header "
    "as an idempotency key, inserts the raw JSON payload into a webhook_events table, and returns 200 OK immediately. "
    "A background retry worker polls for pending or failed events and re-attempts processing with exponential backoff. "
    "After MAX_RETRIES (3), permanently failed events graduate to a dead_letter_queue table for manual inspection. "
    "This guarantees at-least-once delivery without blocking Clerk's retry thread."
)

pdf.set_font("Arial", "B", 10)
pdf.cell(0, 6, "UML Sequence Diagram - Optimistic Locking with Two Concurrent Users", ln=True)
pdf.ln(1)

pdf.set_font("Courier", "", 8)
seq = """User A          User B          API             Database
 |               |               |                  |
 |---GET doc-------------------->|                  |
 |<--doc v=1---------------------|                  |
 |               |---GET doc---->|                  |
 |               |<--doc v=1-----|                  |
 |               |               |                  |
 |---PUT doc v=1--------------->|                  |
 |               |               |--UPDATE v=1----->|
 |               |               |<--OK (1 row)-----|
 |<--200 OK----------------------|                  |
 |               |               |                  |
 |               |---PUT doc v=1>|                  |
 |               |               |--UPDATE v=1----->|
 |               |               |<--OK (0 rows)----|
 |               |<--409 Conflict-|                  |
 |               |               |                  |
 |               |---GET doc---->|                  |
 |               |<--doc v=2-----|                  |
 |               |---PUT doc v=2>|                  |
 |               |               |--UPDATE v=2----->|
 |               |               |<--OK (1 row)-----|
 |               |<--200 OK------|                  |
"""
pdf.multi_cell(0, 3.5, seq)
pdf.ln(1)

pdf.set_font("Arial", "B", 10)
pdf.cell(0, 6, "UML Sequence Diagram - Resilient Webhook Handler", ln=True)
pdf.ln(1)

pdf.set_font("Courier", "", 8)
seq2 = """Clerk           FastAPI         Database        RetryWorker
 |               |               |                  |
 |--POST webhook--------------->|                  |
 |               |--INSERT raw event--------------->|
 |               |<--OK-----------------------------|
 |<--200 OK (acked)-------------|                  |
 |               |               |                  |
 |               |--BG Task: process--------------->|
 |               |<--FAIL (network blip)------------|
 |               |--UPDATE retry_count=1----------->|
 |               |               |                  |
 |               |               |<--Poll failed----|
 |               |               |--RETRY process-->|
 |               |               |<--OK------------|
 |               |               |--UPDATE status=processed->
 |               |               |                  |
"""
pdf.multi_cell(0, 4, seq2)
pdf.ln(2)

pdf.add_page()

pdf.bold_text("2.3 Fault Tolerance Fix - Circuit Breaker with Fallback")
pdf.body_text(
    "Wrap the LLM client in a circuit breaker with three states: Closed (requests pass normally), "
    "Open (requests fail fast without waiting for the 60-second timeout), and Half-Open (one probe request is allowed). "
    "After 5 failures within 60 seconds, the breaker transitions to Open for 30 seconds. During the Open state, "
    "the endpoint returns a cached or generic fallback response. This isolates the failing dependency and prevents "
    "thread-pool exhaustion, converting a cascading failure into a graceful degradation."
)

pdf.bold_text("CAP Theorem Trade-offs")
pdf.body_text(
    "Our webhook design makes a deliberate trade-off: we prioritize Availability and Partition Tolerance over strong Consistency. "
    "By returning 200 OK to Clerk before the subscription row is updated, we accept a brief window - typically a few seconds - "
    "where Clerk and StudySync disagree on the user's premium status. This is eventual consistency. "
    "If we instead chose strong consistency by updating the row before acknowledging, we would block Clerk's retry thread "
    "and risk dropping the event during a network partition. In a billing context, eventual consistency is the correct choice: "
    "a few seconds of stale premium access is far better than permanently leaked access caused by a lost cancellation event. "
    "For the document synchronization problem, Optimistic Locking leans toward Consistency (409 Conflict forces the client to reconcile) "
    "at the cost of slightly reduced availability under high contention. The Circuit Breaker prioritizes Availability by returning "
    "fallback responses rather than hanging indefinitely, accepting temporary inconsistency with the LLM provider."
)

pdf.output("PDC_Assignment4_Report.pdf")
print("PDF generated: PDC_Assignment4_Report.pdf")
