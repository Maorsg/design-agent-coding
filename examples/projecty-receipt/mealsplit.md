# MealSplit — System Blueprint

## 1. System Overview
MealSplit lets a meal organizer upload a receipt, contact friends by phone, collect what each person ordered through browser voice input, and automatically match receipt items to people. It is used by diners who want fast itemized splitting without manual math. The core value is converting receipts and spoken order descriptions into payment requests that settle the split.

## 2. Finite State Diagram
The lifecycle of the primary entity as a Mermaid stateDiagram-v2.

Labels in this diagram are **exactly** the `Meal.status` literals (`RECEIPT_PENDING`, `CONTACTING_FRIENDS`, `FRIENDS_SUBMITTING`, `PROCESSING_RECEIPT`, `MATCHING_DATA`, `REQUESTING_PAYMENT`, `COMPLETE`, `FAILED`). They are not display names and must match Postgres/application enums byte-for-byte.

```mermaid
stateDiagram-v2
    [*] --> RECEIPT_PENDING
    RECEIPT_PENDING --> CONTACTING_FRIENDS: receipt upload confirmed and contact event queued
    CONTACTING_FRIENDS --> FRIENDS_SUBMITTING: friend contact messages accepted
    CONTACTING_FRIENDS --> PROCESSING_RECEIPT: receipt-processing event queued
    FRIENDS_SUBMITTING --> PROCESSING_RECEIPT: receipt OCR in progress
    PROCESSING_RECEIPT --> MATCHING_DATA: receipt analyzed and deadline/all submissions ready
    MATCHING_DATA --> REQUESTING_PAYMENT: allocations and Stripe requests created
    REQUESTING_PAYMENT --> COMPLETE: all payment requests settled as paid
    REQUESTING_PAYMENT --> FAILED: unrecoverable payment workflow failure
    PROCESSING_RECEIPT --> FAILED: receipt processing failed
    COMPLETE --> [*]
    FAILED --> [*]
```

## 3. Data Flow
End-to-end path from client to persistence as a Mermaid flowchart. Label every arrow with protocol or event name.

```mermaid
flowchart LR
    Organizer[Organizer Browser] -->|HTTPS POST /meals| MealAPI[Meal API & State Service]
    MealAPI -->|SQL INSERT meals, participants| PG[(Postgres)]
    MealAPI -->|HTTPS presigned receipt upload URL| Organizer
    Organizer -->|HTTPS PUT receipt image| ReceiptS3[(S3 Receipt Bucket)]
    Organizer -->|HTTPS POST /meals/{mealId}/receipt-submitted| MealAPI
    MealAPI -->|SQL UPDATE meals.receipt_status| PG
    MealAPI -->|SQS ReceiptSubmittedEvent| ReceiptQ[sqs://receipt-processing-queue]
    MealAPI -->|SQS FriendsContactRequestedEvent| ContactQ[sqs://friend-contact-queue]

    ContactQ -->|SQS receive FriendsContactRequestedEvent| Notify[Notification Service]
    Notify -->|SQL INSERT notification_deliveries| PG
    Notify -->|HTTPS Twilio SMS friend link| Friends[Friends Browsers]

    Friends -->|HTTPS POST /friend-submissions/audio-upload-url| Voice[Friend Voice Submission Service]
    Voice -->|SQL INSERT friend_submissions| PG
    Voice -->|HTTPS presigned audio upload URL| Friends
    Friends -->|HTTPS PUT audio/webm| AudioS3[(S3 Audio Bucket)]
    Friends -->|HTTPS POST /friend-submissions/{submissionId}/complete| Voice
    Voice -->|HTTPS speech-to-text request| Transcription[Transcription Provider]
    Transcription -->|HTTPS transcript response| Voice
    Voice -->|SQL UPDATE friend_submissions| PG
    Voice -->|SQS FriendOrderTranscribedEvent| FriendTranscriptQ[sqs://matching-friend-transcribed-queue]

    ReceiptQ -->|SQS receive ReceiptSubmittedEvent| ReceiptWorker[Receipt Processing Worker]
    ReceiptWorker -->|HTTPS GET receipt image| ReceiptS3
    ReceiptWorker -->|HTTPS AWS Textract AnalyzeExpense| OCR[AWS Textract]
    OCR -->|HTTPS OCR response| ReceiptWorker
    ReceiptWorker -->|SQL INSERT receipt_processing_jobs, receipt_items| PG
    ReceiptWorker -->|SQS ReceiptAnalyzedEvent| ReceiptAnalyzedQ[sqs://matching-receipt-analyzed-queue]

    ReceiptAnalyzedQ -->|SQS receive ReceiptAnalyzedEvent| MatchPay[Matching & Payment Service]
    FriendTranscriptQ -->|SQS receive FriendOrderTranscribedEvent| MatchPay
    MatchPay -->|HTTPS GET /internal/meals/{mealId}/context| MealAPI
    MatchPay -->|SQL INSERT match_jobs, allocations, payment_requests| PG
    MatchPay -->|HTTPS Stripe Checkout Session API| Stripe[Stripe]
    Stripe -->|HTTPS checkout URL response| MatchPay
    MatchPay -->|SQS PaymentRequestCreatedEvent| PaymentNotifyQ[sqs://payment-notification-queue]

    PaymentNotifyQ -->|SQS receive PaymentRequestCreatedEvent| Notify
    Notify -->|HTTPS Twilio SMS payment link| Friends

    Stripe -->|HTTPS POST /webhooks/stripe| MatchPay
    MatchPay -->|SQL UPDATE payment_requests| PG
    MatchPay -->|SQS PaymentSettledEvent| SettledQ[sqs://payment-settled-queue]
    SettledQ -->|SQS receive PaymentSettledEvent| MealAPI
    MealAPI -->|SQL UPDATE meals.status| PG
    Organizer -->|HTTPS GET /meals/{mealId}/status| MealAPI
```

## 4. Shared Data Contract
This is the single source of truth for all interfaces. Every component agent MUST use these definitions exactly — no agent may invent schemas.

### 4a. Database Schemas
For each core entity, a table:

#### Meal
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Meal split identifier. |
| organizer_name | text | not null | Human-readable organizer name. |
| organizer_phone_e164 | text | not null | Organizer phone in E.164 format. |
| currency | char(3) | not null | ISO 4217 currency code, e.g. USD. |
| status | text | not null | One of `RECEIPT_PENDING`, `CONTACTING_FRIENDS`, `FRIENDS_SUBMITTING`, `PROCESSING_RECEIPT`, `MATCHING_DATA`, `REQUESTING_PAYMENT`, `COMPLETE`, `FAILED`. |
| receipt_object_key | text | nullable | S3 key for uploaded receipt image. |
| receipt_status | text | not null | One of `NOT_UPLOADED`, `UPLOADED`, `PROCESSING`, `ANALYZED`, `FAILED`. |
| friend_submission_deadline_at | timestamptz | not null | Matching may proceed when this time passes. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |

#### Participant
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Participant identifier. |
| meal_id | uuid | FK Meal.id, not null | Parent meal. |
| display_name | text | nullable | Optional friend name. |
| phone_e164 | text | not null | Participant phone in E.164 format. |
| contact_status | text | not null | One of `PENDING`, `SENT`, `FAILED`. |
| submission_status | text | not null | One of `PENDING`, `SUBMITTED`, `TRANSCRIBED`, `FAILED`, `SKIPPED`. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |
| meal_phone_unique | text | unique(meal_id, phone_e164) | Enforce one participant per phone per meal. |

#### NotificationDelivery
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Notification delivery identifier. |
| meal_id | uuid | not null | Related meal. |
| participant_id | uuid | nullable | Related participant when applicable. |
| notification_type | text | not null | One of `FRIEND_CONTACT`, `PAYMENT_REQUEST`. |
| channel | text | not null | `SMS`. |
| destination_phone_e164 | text | not null | Destination phone in E.164 format. |
| status | text | not null | One of `PENDING`, `SENT`, `FAILED`. |
| provider_message_id | text | nullable | Twilio message SID. |
| error_message | text | nullable | Provider or validation error. |
| source_event_id | uuid | not null | Event ID that caused this delivery. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |
| source_event_unique | uuid | unique(source_event_id, destination_phone_e164, notification_type) | Idempotency key. |

#### ReceiptProcessingJob
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Receipt job identifier. |
| meal_id | uuid | not null | Related meal. |
| receipt_object_key | text | not null | S3 key for receipt. |
| status | text | not null | One of `PENDING`, `PROCESSING`, `ANALYZED`, `FAILED`. |
| ocr_text | text | nullable | Raw OCR text. |
| subtotal_cents | integer | nullable | Parsed subtotal. |
| total_tax_cents | integer | nullable | Parsed tax. |
| total_tip_cents | integer | nullable | Parsed tip if present. |
| total_cents | integer | nullable | Parsed total. |
| error_message | text | nullable | Processing error. |
| source_event_id | uuid | not null | ReceiptSubmittedEvent ID. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |
| source_event_unique | uuid | unique(source_event_id) | Idempotency key. |

#### ReceiptItem
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Receipt line item identifier. |
| meal_id | uuid | not null | Related meal. |
| receipt_processing_job_id | uuid | FK ReceiptProcessingJob.id, not null | Job that produced this item. |
| external_line_number | integer | not null | Line number from parsed receipt. |
| name | text | not null | Item name. |
| quantity | numeric(10,2) | not null | Parsed quantity. |
| unit_cost_cents | integer | not null | Unit cost in cents. |
| total_cost_cents | integer | not null | Line total in cents. |
| confidence | numeric(5,4) | not null | OCR/parser confidence from 0 to 1. |
| created_at | timestamptz | not null | Creation timestamp. |
| meal_line_unique | text | unique(meal_id, external_line_number) | Prevent duplicate line items. |

#### FriendSubmission
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Friend submission identifier. |
| meal_id | uuid | not null | Related meal. |
| participant_id | uuid | not null | Participant submitting. |
| audio_object_key | text | nullable | S3 key for uploaded audio. |
| transcript_text | text | nullable | Raw transcript. |
| normalized_requested_items | jsonb | nullable | JSON string array of item names mentioned by friend. |
| status | text | not null | One of `UPLOAD_PENDING`, `AUDIO_UPLOADED`, `TRANSCRIBING`, `TRANSCRIBED`, `FAILED`. |
| transcription_confidence | numeric(5,4) | nullable | Speech-to-text confidence from 0 to 1. |
| error_message | text | nullable | Submission/transcription error. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |
| participant_once_unique | uuid | unique(meal_id, participant_id) | One active submission per participant per meal. |

#### MatchJob
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Matching job identifier. |
| meal_id | uuid | not null | Related meal. |
| status | text | not null | One of `WAITING_FOR_DATA`, `MATCHING`, `MATCHED`, `FAILED`. |
| receipt_analyzed_event_id | uuid | nullable | ReceiptAnalyzedEvent used for matching. |
| expected_participant_count | integer | not null | Number of participants from Meal API context. |
| received_submission_count | integer | not null | Number of transcribed submissions available. |
| error_message | text | nullable | Matching error. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |
| meal_unique | uuid | unique(meal_id) | One match job per meal. |

#### Allocation
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Allocation identifier. |
| meal_id | uuid | not null | Related meal. |
| participant_id | uuid | not null | Participant charged. |
| receipt_item_id | uuid | nullable | Matched receipt item when available. |
| item_name | text | not null | Allocated item name. |
| amount_cents | integer | not null | Allocated amount in cents. |
| currency | char(3) | not null | ISO 4217 currency code. |
| match_confidence | numeric(5,4) | not null | Matching confidence from 0 to 1. |
| match_reason | text | not null | Short explanation of the match. |
| created_at | timestamptz | not null | Creation timestamp. |
| participant_item_unique | text | unique(meal_id, participant_id, receipt_item_id, item_name) | Prevent duplicate allocations. |

#### PaymentRequest
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id | uuid | PK, not null | Payment request identifier. |
| meal_id | uuid | not null | Related meal. |
| participant_id | uuid | not null | Participant being charged. |
| phone_e164 | text | not null | Destination phone in E.164 format. |
| amount_cents | integer | not null | Requested amount in cents. |
| currency | char(3) | not null | ISO 4217 currency code. |
| status | text | not null | One of `CREATED`, `REQUESTED`, `PAID`, `FAILED`, `CANCELED`. |
| stripe_payment_link_url | text | nullable | Checkout/payment URL; null while `CREATED` and **also** null on `FAILED` when Checkout Session creation never returned a URL. Non-null when `REQUESTED` or `PAID`, and **may** be non-null on `FAILED` if SMS was requested but payment later failed provider-side. |
| stripe_checkout_session_id | text | nullable | Stripe Checkout Session ID; null while `CREATED` and **also** null on `FAILED` when session creation never returned an ID. Non-null when `REQUESTED` or `PAID`, and **may** be non-null on `FAILED` if a session was created before failure. |
| requested_at | timestamptz | nullable | Time payment SMS was requested. |
| paid_at | timestamptz | nullable | Time payment was settled. |
| source_match_job_id | uuid | FK MatchJob.id, not null | Job that created this request. |
| created_at | timestamptz | not null | Creation timestamp. |
| updated_at | timestamptz | not null | Last update timestamp. |
| participant_payment_unique | uuid | unique(meal_id, participant_id) | One payment request per participant per meal. |

### 4b. Event Schemas
Every async message published to a queue, as a TypeScript interface:

```typescript
// Queue: receipt-processing-queue
interface ReceiptSubmittedEvent {
  eventId: string;
  occurredAt: string;
  mealId: string;
  receiptObjectKey: string;
  organizerPhoneE164: string;
  currency: string;
}
```

```typescript
// Queue: friend-contact-queue
interface FriendsContactRequestedEvent {
  eventId: string;
  occurredAt: string;
  mealId: string;
  organizerName: string;
  submissionUrlBase: string;
  deadlineAt: string;
  participants: FriendContactParticipant[];
}

interface FriendContactParticipant {
  participantId: string;
  phoneE164: string;
  displayName: string | null;
}
```

```typescript
// Queue: matching-receipt-analyzed-queue
interface ReceiptAnalyzedEvent {
  eventId: string;
  occurredAt: string;
  mealId: string;
  currency: string;
  subtotalCents: number;
  totalTaxCents: number;
  totalTipCents: number;
  totalCents: number;
  items: ReceiptAnalyzedItem[];
}

interface ReceiptAnalyzedItem {
  receiptItemId: string;
  lineNumber: number;
  name: string;
  quantity: number;
  unitCostCents: number;
  totalCostCents: number;
  confidence: number;
}
```

```typescript
// Queue: matching-friend-transcribed-queue
interface FriendOrderTranscribedEvent {
  eventId: string;
  occurredAt: string;
  mealId: string;
  participantId: string;
  phoneE164: string;
  submissionId: string;
  transcriptText: string;
  normalizedRequestedItems: string[];
  confidence: number;
}
```

```typescript
// Queue: payment-notification-queue — publish only after `stripePaymentLinkUrl` is populated (Checkout succeeded).
interface PaymentRequestCreatedEvent {
  eventId: string;
  occurredAt: string;
  mealId: string;
  participantId: string;
  phoneE164: string;
  paymentRequestId: string;
  amountCents: number;
  currency: string;
  stripePaymentLinkUrl: string;
}
```

```typescript
// Queue: payment-settled-queue — only successful settlements appear on this contract; `status` is always the literal "PAID".
interface PaymentSettledEvent {
  eventId: string;
  occurredAt: string;
  mealId: string;
  participantId: string;
  paymentRequestId: string;
  amountCents: number;
  currency: string;
  provider: string;
  providerPaymentId: string;
  status: "PAID";
}
```

### 4c. API Schemas
Every synchronous request/response boundary, as TypeScript interfaces:

```typescript
// POST /meals
interface CreateMealRequest {
  organizerName: string;
  organizerPhoneE164: string;
  currency: string;
  participantPhonesE164: string[];
  friendSubmissionDeadlineAt: string;
}

interface CreateMealResponse {
  mealId: string;
  status: string;
  receiptStatus: string;
  receiptUploadUrl: string;
  receiptObjectKey: string;
  participants: CreateMealParticipant[];
  createdAt: string;
}

interface CreateMealParticipant {
  participantId: string;
  phoneE164: string;
  displayName: string | null;
}
```

```typescript
// POST /meals/{mealId}/receipt-submitted
interface ConfirmReceiptUploadRequest {
  mealId: string;
  receiptObjectKey: string;
}

interface ConfirmReceiptUploadResponse {
  mealId: string;
  status: string;
  receiptStatus: string;
  receiptProcessingQueued: boolean;
  friendsContactQueued: boolean;
}
```

```typescript
// GET /meals/{mealId}/status
interface GetMealStatusRequest {
  mealId: string;
}

interface GetMealStatusResponse {
  mealId: string;
  status: string;
  receiptStatus: string;
  currency: string;
  participantCount: number;
  participants: MealStatusParticipant[];
  totalRequestedCents: number;
  totalPaidCents: number;
  updatedAt: string;
}

interface MealStatusParticipant {
  participantId: string;
  phoneE164: string;
  contactStatus: string;
  submissionStatus: string;
}
```

```typescript
// GET /internal/meals/{mealId}/context
interface GetMealContextRequest {
  mealId: string;
}

interface GetMealContextResponse {
  mealId: string;
  organizerName: string;
  organizerPhoneE164: string;
  currency: string;
  status: string;
  friendSubmissionDeadlineAt: string;
  participants: MealContextParticipant[];
}

interface MealContextParticipant {
  participantId: string;
  phoneE164: string;
  displayName: string | null;
  submissionStatus: string;
}
```

```typescript
// POST /internal/meals/{mealId}/receipt-status
interface UpdateReceiptStatusRequest {
  mealId: string;
  /**
   * Worker-reported receipt OCR state. Allowed pairs with `mealStatus` are exactly:
   * - `PROCESSING` + `PROCESSING_RECEIPT` (job started or still running)
   * - `ANALYZED` + `MATCHING_DATA` (items persisted and analyzed event will be or was published)
   * - `FAILED` + `FAILED` (terminal; `errorMessage` required)
   * Meal API rejects any other combination, any step backwards from `ANALYZED`/`FAILED`, or `ANALYZED` without a successful items write.
   */
  receiptStatus: "PROCESSING" | "ANALYZED" | "FAILED";
  mealStatus: "PROCESSING_RECEIPT" | "MATCHING_DATA" | "FAILED";
  errorMessage: string | null;
}

interface UpdateReceiptStatusResponse {
  mealId: string;
  receiptStatus: string;
  status: string;
  updatedAt: string;
}
```

```typescript
// POST /friend-submissions/audio-upload-url
interface CreateFriendAudioUploadUrlRequest {
  mealId: string;
  participantId: string;
}

interface CreateFriendAudioUploadUrlResponse {
  submissionId: string;
  mealId: string;
  participantId: string;
  audioUploadUrl: string;
  audioObjectKey: string;
  expiresAt: string;
}
```

```typescript
// POST /friend-submissions/{submissionId}/complete
interface CompleteFriendSubmissionRequest {
  submissionId: string;
  mealId: string;
  participantId: string;
  audioObjectKey: string;
}

interface CompleteFriendSubmissionResponse {
  submissionId: string;
  mealId: string;
  participantId: string;
  status: string;
  transcribed: boolean;
}
```

```typescript
// POST /webhooks/stripe
interface StripeWebhookRequest {
  payload: string;
  signature: string;
}

interface StripeWebhookResponse {
  received: boolean;
}
```

```typescript
// POST /internal/meals/{mealId}/participants/{participantId}/status
interface UpdateParticipantStatusRequest {
  mealId: string;
  participantId: string;
  contactStatus: "SENT" | "FAILED" | null;
  submissionStatus: "SUBMITTED" | "TRANSCRIBED" | "FAILED" | "SKIPPED" | null;
  source: "notification-service" | "friend-voice-submission-service" | "meal-api-deadline-worker";
  errorMessage: string | null;
}

interface UpdateParticipantStatusResponse {
  mealId: string;
  participantId: string;
  contactStatus: string;
  submissionStatus: string;
  updatedAt: string;
}
```

### 4d. Cross-Component State Rules
These rules remove ambiguity for autonomous component agents.

- **Meal status names:** `Meal.status` values are exactly the enum names shown in the `Meal` table and in the state diagram. Agents must not create display-case alternatives such as `ReceiptSubmitted`, `AnalyzingReceipt`, or `RequestingPayment`.
- **Participant status ownership:** Only Meal API & State Service writes `participants` rows. Notification Service, Friend Voice Submission Service, and the Meal API deadline worker report changes only through `POST /internal/meals/{mealId}/participants/{participantId}/status` with a `source` claim; those components must never update `participants` directly. In each request, fields that stay unchanged MUST be `null` (for example Notification Service sets `contact_status` only and leaves `submission_status` null). Meal API accepts monotonic updates only: `contact_status PENDING -> SENT|FAILED`; `submission_status PENDING -> SUBMITTED -> TRANSCRIBED` or `PENDING|SUBMITTED -> FAILED`; after `friend_submission_deadline_at`, the deadline worker moves `PENDING` or `SUBMITTED` still waiting on transcription to `SKIPPED` immediately before matching runs. `SKIPPED` is terminal for submission.
- **Participant status reporting map:** Notification Service reports `contact_status` `SENT` after Twilio accepts the send, or `FAILED` after permanent provider error, referencing the `FriendsContactRequestedEvent` or `PaymentRequestCreatedEvent` `eventId` in logs only. Friend Voice Submission Service reports `SUBMITTED` when audio upload is committed and `TRANSCRIBED` or `FAILED` when transcription finishes. It should not set `contact_status`. Deadline worker sets `submission_status=SKIPPED` only.
- **Receipt status transitions:** Receipt upload confirmation sets `receipt_status=UPLOADED` and meal `status=CONTACTING_FRIENDS`. Receipt Processing Worker may then call the internal receipt-status endpoint only with the allowed `(receiptStatus, mealStatus)` pairs documented on `UpdateReceiptStatusRequest`. Meal API rejects backwards transitions from terminal `receipt_status` values (`ANALYZED`, `FAILED`) to `PROCESSING`, or `ANALYZED` without persisted items.
- **Receipt object keys:** Meal API must generate receipt object keys as `receipts/{mealId}/{receiptId}.{ext}` (leading `receipts/` segment is required; `{receiptId}` is an opaque UUID chosen by Meal API). `{ext}` is one of `jpg`, `jpeg`, `png`, `heic`, or `pdf`. `ConfirmReceiptUploadRequest.receiptObjectKey` must equal the key originally returned by `CreateMealResponse`; callers cannot choose arbitrary S3 keys. Workers read from `s3://S3_RECEIPT_BUCKET/` using the full key string including the `receipts/` prefix.
- **Receipt parser rules:** Map `TEXTRACT_FEATURES` to a single Textract API: default **unset or `EXPENSE`** → call `AnalyzeExpense` (recommended for receipts); **`TABLES,FORMS`** (comma-separated, case-insensitive) → call `AnalyzeDocument` with those `FeatureTypes` and do not call `AnalyzeExpense`. For `AnalyzeExpense`, parse item rows from line-item groups first, then fall back to summary or table-like fields. For `AnalyzeDocument`, rely primarily on table rows with one text description and one positive currency amount. Exclude subtotal, tax, tip, total, balance, payment, change, discounts, and negative lines from `ReceiptItem`. Store subtotal/tax/tip/total when Textract summary fields or parser confidence support them; otherwise leave nullable totals null and still publish item rows when line items exist.
- **Receipt analyzed publishing:** Treat `ReceiptProcessingJob.id` (or a dedicated UUID column written when the job is created) as the canonical `ReceiptAnalyzedEvent.eventId`; never mint a fresh UUID per publish attempt. Publish only after `receipt_items`, job status `ANALYZED`, and any outbox row for the analyzed event are committed in one transaction (or after DB commit plus an at-least-once outbox relay). SQS publish retries MUST reuse the same `eventId`; redelivered SQS messages must not create duplicate jobs or duplicate line items thanks to `source_event_unique` / line uniques.
- **Receipt/contact workflow publishing:** `POST /meals/{mealId}/receipt-submitted` must commit `meals`, `participants`, and **durable outbox rows** for `ReceiptSubmittedEvent` and `FriendsContactRequestedEvent` (each with stable `eventId`, payload, publish state) in the **same** database transaction before any HTTP 200. A separate dispatcher or the same process drains the outbox to SQS with retries; gap between commit and publish MUST NOT change `eventId`. Replays return the same response flags and must not insert second outbox rows for the same logical event (unique on `(meal_id, event_kind)` or equivalent).
- **Deadline-triggered matching:** Matching & Payment Service may run matching when it has consumed exactly one `ReceiptAnalyzedEvent` for the meal **and** either (a) every participant in Meal API context has `submission_status=TRANSCRIBED`, or (b) `friend_submission_deadline_at` is in the past. For (b), a scheduler in Matching & Payment Service (or a dedicated worker) MUST poll at least once per minute, call Meal API context, and rely on the Meal API deadline worker so that every participant still `PENDING` or `SUBMITTED` without transcription becomes `SKIPPED` before matching reads context again. Matching MUST NOT use `SKIPPED` participants as voice-order inputs; item and tax/tip allocation for their share follows the unmatched/even-split rules among **non-**`SKIPPED` participants only (they receive no `PaymentRequest`).
- **Deterministic matching and allocation:** Normalize item names by lowercasing, stripping punctuation, collapsing whitespace, and singularizing simple plurals. Match exact normalized names first, then deterministic token-overlap (Jaccard or token multiset) ties broken by ascending `external_line_number`, then ascending `participantId`. **Shared items:** when multiple participants name the same receipt line, split `total_cost_cents` evenly in integer cents; assign remainder +1 cents in round-robin order sorted by `participantId` until the line sum is exact. **Unmatched lines:** receipt lines with no matched participant stay in the pool; after direct matches, distribute unmatched line totals (and any items excluded from matching such as ambiguous rows) across participants who received at least one matched line, proportional to each participant’s matched pre-tax subtotal; remainder cents by `participantId`. **Tax and tip:** allocate parsed `total_tax_cents` and `total_tip_cents` the same way as unmatched pool—proportional to matched pre-tax subtotals, then remainder by `participantId`; if no one matched a line, fall back to even split across participants **excluding** `SKIPPED`. **Rounding:** every allocation is an integer; after each proportional split, reconcile so the meal’s charged total equals either `totalCents` when reliable, otherwise sum of allocated line items plus allocated tax and tip. **Unmatched with zero matched participants:** split all item, tax, and tip amounts evenly across all participants not `SKIPPED`; if everyone is `SKIPPED`, matching is invalid and the job should `FAILED`.
- **Payment requests versus skipped participants:** Matching & Payment Service creates at most one `PaymentRequest` per participant with `submission_status` not `SKIPPED` after matching; `SKIPPED` participants MUST NOT receive a `PaymentRequest` or `PaymentRequestCreatedEvent`.
- **Stripe Checkout and webhook contract:** Each Checkout Session MUST set `metadata.mealId`, `metadata.participantId`, `metadata.paymentRequestId`, and `metadata.sourceMatchJobId`. `POST /webhooks/stripe` MUST verify `Stripe-Signature` with `STRIPE_WEBHOOK_SECRET`. Process only events with `type=checkout.session.completed`, `payment_status=paid`, and metadata equal to stored session values; respond `200` quickly for duplicate replays without double-settling. For any other event type, respond `200` and perform no payment side-effects (ack-only). Ignore sessions missing required metadata. On success store `stripe_checkout_session_id`, derive `providerPaymentId` from the PaymentIntent id when present else the Checkout Session id, set `PaymentRequest.status=PAID`, and publish exactly one `PaymentSettledEvent` with `status: "PAID"` idempotent on Stripe `event.id` or `(paymentRequestId, providerPaymentId)`.
- **Payment notification events:** Emit `PaymentRequestCreatedEvent` only when `stripe_payment_link_url` is non-null; never publish this event for `FAILED` checkout creation (those rows stay internal with nullable URL/session).
- **Settlement completion:** Meal API applies `PaymentSettledEvent` only when `status` is exactly `PAID`; any other `status` value is rejected at the contract boundary (this queue never carries failures). Ignore duplicate applies for the same `paymentRequestId`. Meal API marks `Meal.status=COMPLETE` when, for every participant row with `submission_status != SKIPPED`, it has applied exactly one settled `paymentRequestId` whose `participantId` matches, and no settled rows exist for `SKIPPED` participants. This matches the invariant that non-skipped participants receive exactly one payment request. Failures and cancellations remain in Matching & Payment Service (`PaymentRequest` `FAILED`/`CANCELED`) and MUST NOT emit `PaymentSettledEvent`.

### 4e. Environment Variable Registry
Every env var any component needs, in one place:

| Variable | Owner Component | Description |
|----------|----------------|-------------|
| DATABASE_URL | shared | Postgres connection string. |
| AWS_REGION | shared | AWS region for S3, SQS, and Textract. |
| S3_RECEIPT_BUCKET | Meal API & State Service, Receipt Processing Worker | Bucket for receipt images. |
| S3_AUDIO_BUCKET | Friend Voice Submission Service | Bucket for friend audio recordings. |
| RECEIPT_PROCESSING_QUEUE_URL | Meal API & State Service, Receipt Processing Worker | SQS URL for `ReceiptSubmittedEvent`. |
| FRIEND_CONTACT_QUEUE_URL | Meal API & State Service, Notification Service | SQS URL for `FriendsContactRequestedEvent`. |
| MATCHING_RECEIPT_ANALYZED_QUEUE_URL | Receipt Processing Worker, Matching & Payment Service | SQS URL for `ReceiptAnalyzedEvent`. |
| MATCHING_FRIEND_TRANSCRIBED_QUEUE_URL | Friend Voice Submission Service, Matching & Payment Service | SQS URL for `FriendOrderTranscribedEvent`. |
| PAYMENT_NOTIFICATION_QUEUE_URL | Matching & Payment Service, Notification Service | SQS URL for `PaymentRequestCreatedEvent`. |
| PAYMENT_SETTLED_QUEUE_URL | Matching & Payment Service, Meal API & State Service | SQS URL for `PaymentSettledEvent`. |
| PUBLIC_APP_BASE_URL | Meal API & State Service, Notification Service | Public URL used to generate friend submission links. |
| INTERNAL_API_BASE_URL | Matching & Payment Service, Receipt Processing Worker | Origin for Meal API internal HTTPS calls (`https://meal-api.internal` style); must include scheme and no trailing slash ambiguity in clients. |
| INTERNAL_API_TOKEN | Meal API & State Service, Matching & Payment Service, Receipt Processing Worker | Bearer token for internal service-to-service API calls. |
| JWT_SECRET | Meal API & State Service, Friend Voice Submission Service | Secret for signing/verifying browser session tokens. |
| TWILIO_ACCOUNT_SID | Notification Service | Twilio account SID for SMS. |
| TWILIO_AUTH_TOKEN | Notification Service | Twilio auth token; must never be logged. |
| TWILIO_FROM_PHONE_E164 | Notification Service | Sender phone number in E.164 format. |
| TRANSCRIPTION_API_KEY | Friend Voice Submission Service | Speech-to-text provider API key; must never be logged. |
| TEXTRACT_FEATURES | Receipt Processing Worker | Selects Textract API: default unset or `EXPENSE` → `AnalyzeExpense`; explicit `TABLES,FORMS` → `AnalyzeDocument` with those feature types. Case-insensitive; no mixing `EXPENSE` with table flags in one run. |
| STRIPE_SECRET_KEY | Matching & Payment Service | Stripe API secret key; must never be logged. |
| STRIPE_WEBHOOK_SECRET | Matching & Payment Service | Stripe webhook signing secret; must never be logged. |
| PAYMENT_SUCCESS_URL | Matching & Payment Service | Redirect URL after successful Stripe payment. |
| PAYMENT_CANCEL_URL | Matching & Payment Service | Redirect URL after canceled Stripe payment. |
| LOG_LEVEL | shared | Runtime log level. |

---

## 5. Component Handoff Sheets

One sheet per deployable component. Each sheet is fully self-contained — an agent given only this sheet plus Section 4 can build and test the component independently.

---

### Component: Meal API & State Service

**Stack:** TypeScript / Node.js / Fastify / Postgres / AWS SDK  
**Owns:** `meals`, `participants`, periodic **deadline worker** (invokes internal participant-status updates), `sqs://receipt-processing-queue` publisher, `sqs://friend-contact-queue` publisher, `sqs://payment-settled-queue` consumer, `s3://S3_RECEIPT_BUCKET/receipts/`

#### What It Does
This component creates meal split sessions, stores the organizer and participant list, issues presigned receipt upload URLs, and starts the split workflow after the organizer confirms the receipt upload. It is the authoritative source for meal lifecycle status and participant contact/submission status. It exposes internal endpoints used by workers to update receipt state and participant contact/submission fields without bypassing ownership rules. It runs a deadline pass that marks non-transcribed participants `SKIPPED` when required for matching. It consumes settlement events and marks the meal complete when every non-skipped participant’s payment has settled per Section 4d.

#### Exposes
Exactly what this component makes available to others. Use schema names from Section 4 — never define new schemas here.

- `POST /meals` → accepts `CreateMealRequest` → returns `CreateMealResponse`
- `POST /meals/{mealId}/receipt-submitted` → accepts `ConfirmReceiptUploadRequest` → returns `ConfirmReceiptUploadResponse`
- `GET /meals/{mealId}/status` → accepts `GetMealStatusRequest` → returns `GetMealStatusResponse`
- `GET /internal/meals/{mealId}/context` → accepts `GetMealContextRequest` → returns `GetMealContextResponse`
- `POST /internal/meals/{mealId}/receipt-status` → accepts `UpdateReceiptStatusRequest` → returns `UpdateReceiptStatusResponse`
- `POST /internal/meals/{mealId}/participants/{participantId}/status` → accepts `UpdateParticipantStatusRequest` → returns `UpdateParticipantStatusResponse`
- Publishes `ReceiptSubmittedEvent` → `sqs://receipt-processing-queue` after receipt upload confirmation
- Publishes `FriendsContactRequestedEvent` → `sqs://friend-contact-queue` after receipt upload confirmation

#### Consumes
Exactly what this component depends on from others.

- Subscribes `PaymentSettledEvent` from `sqs://payment-settled-queue`

#### Design & Performance Considerations
Per-component watch-outs an agent must account for while building. Cover:
- **Dependencies:** Postgres, S3 receipt bucket, SQS queues, AWS credentials, and any deployment routing for public HTTPS endpoints must exist before this component can function.
- **Latency / throughput targets:** `POST /meals` and `GET /meals/{mealId}/status` p99 under 300 ms excluding AWS transient latency; support at least 50 meal creations/sec.
- **Failure modes:** If S3 presign fails, fail the request without creating an unusable meal; if SQS publish fails after DB update, retry with exponential backoff and return 503 if still unsuccessful.
- **Idempotency:** `POST /meals/{mealId}/receipt-submitted` must be safe to replay for the same `mealId` and `receiptObjectKey`; durable outbox rows prevent duplicate `eventId`s for workflow-start events (Section 4d).
- **Data ownership boundary:** This component must only write `meals` and `participants`; it must never write receipt items, submissions, allocations, payment requests, or notification deliveries.
- **Security surface:** Public endpoints require browser auth or signed organizer token; internal endpoints require `INTERNAL_API_TOKEN`; never log phone numbers in full, presigned URLs, JWT secrets, or internal tokens.

#### Acceptance Criteria
Concrete, testable statements. An agent should write tests that verify each.

- [ ] `POST /meals` persists one meal and one participant row per unique phone number and returns a valid presigned receipt upload URL.
- [ ] `POST /meals/{mealId}/receipt-submitted` updates receipt status and publishes exactly one `ReceiptSubmittedEvent` and one `FriendsContactRequestedEvent` when replayed multiple times.
- [ ] `GET /internal/meals/{mealId}/context` rejects requests without a valid internal bearer token.
- [ ] Consuming `PaymentSettledEvent` records each `paymentRequestId` once and sets meal status to `COMPLETE` only when every non-`SKIPPED` participant has a settled payment, per Section 4d.
- [ ] If SQS is unavailable during receipt confirmation, the API returns 503 and does not falsely report workflow start.

#### Agent Seed Prompt
A copy-paste prompt to boot a coding agent on this component. Include all context the agent needs; reference Section 4 by name.

> You are building **Meal API & State Service** for the **MealSplit** system.
>
> **What to build:** Build a TypeScript Fastify service that creates meal split sessions, owns meal and participant state, issues presigned S3 receipt upload URLs, confirms receipt uploads, runs a deadline worker that marks stuck participants `SKIPPED`, publishes workflow-start events (outbox-backed), exposes meal status/context APIs plus internal receipt and participant status endpoints, and consumes payment settlement events to update meal completion state.
>
> **You own:** `meals`, `participants`, a periodic deadline worker, publishing to `sqs://receipt-processing-queue`, publishing to `sqs://friend-contact-queue`, consuming `sqs://payment-settled-queue`, and `s3://S3_RECEIPT_BUCKET/receipts/`.
>
> **You must expose:** `POST /meals` using `CreateMealRequest` and `CreateMealResponse`; `POST /meals/{mealId}/receipt-submitted` using `ConfirmReceiptUploadRequest` and `ConfirmReceiptUploadResponse`; `GET /meals/{mealId}/status` using `GetMealStatusRequest` and `GetMealStatusResponse`; `GET /internal/meals/{mealId}/context` using `GetMealContextRequest` and `GetMealContextResponse`; `POST /internal/meals/{mealId}/receipt-status` using `UpdateReceiptStatusRequest` and `UpdateReceiptStatusResponse`; `POST /internal/meals/{mealId}/participants/{participantId}/status` using `UpdateParticipantStatusRequest` and `UpdateParticipantStatusResponse`; publish `ReceiptSubmittedEvent` and `FriendsContactRequestedEvent`.
>
> **You must consume:** `PaymentSettledEvent` from `sqs://payment-settled-queue`.
>
> **Do not invent any new schemas.** All types are defined in the Shared Data Contract (Section 4 of the blueprint). Copy them exactly into your codebase.
>
> **Design constraints:**
> - Dependencies (must be running first): Postgres, S3 receipt bucket, SQS queues, AWS credentials, public HTTPS routing.
> - Latency target: p99 under 300 ms for normal API requests excluding transient AWS delays.
> - On downstream failure: retry SQS/S3 operations with exponential backoff; return 503 when workflow-start events cannot be durably published.
> - Idempotency: yes; receipt confirmation must not duplicate events for the same `mealId` and `receiptObjectKey` (outbox + stable event IDs per Section 4).
> - Must never touch: `notification_deliveries`, `receipt_processing_jobs`, `receipt_items`, `friend_submissions`, `match_jobs`, `allocations`, `payment_requests`.
> - Auth / secrets: public browser auth or signed organizer token; internal bearer token from `INTERNAL_API_TOKEN`; do not log full phone numbers, presigned URLs, JWT secrets, or tokens.
>
> **Done when:** tests prove meal creation, receipt confirmation, event publishing idempotency, internal auth rejection, settlement consumption, and SQS failure behavior.

---

### Component: Notification Service

**Stack:** TypeScript / Node.js / SQS Worker / Postgres / Twilio SDK  
**Owns:** `notification_deliveries`, `sqs://friend-contact-queue` consumer, `sqs://payment-notification-queue` consumer

#### What It Does
This component sends SMS messages to friends for two purposes: collecting spoken order submissions and requesting payment. It records every delivery attempt and provider response for auditability and retry safety. It is the only component that talks to Twilio.

#### Exposes
Exactly what this component makes available to others. Use schema names from Section 4 — never define new schemas here.

- No synchronous HTTP API.
- Consumes queue messages and creates external SMS side effects.

#### Consumes
Exactly what this component depends on from others.

- Subscribes `FriendsContactRequestedEvent` from `sqs://friend-contact-queue`
- Subscribes `PaymentRequestCreatedEvent` from `sqs://payment-notification-queue`
- Calls `POST /internal/meals/{mealId}/participants/{participantId}/status` on Meal API (see `UpdateParticipantStatusRequest`, `source: "notification-service"`) to reflect SMS outcomes
- Calls Twilio SMS API over HTTPS

#### Design & Performance Considerations
Per-component watch-outs an agent must account for while building. Cover:
- **Dependencies:** Postgres, SQS queues, Twilio account credentials, `PUBLIC_APP_BASE_URL`, `INTERNAL_API_BASE_URL`, and `INTERNAL_API_TOKEN` for Meal API participant-status callbacks must be configured before this worker can operate.
- **Latency / throughput targets:** Process at least 100 SMS messages/minute; each SQS message should be acknowledged within 10 seconds after Twilio accepts the request.
- **Failure modes:** If Twilio returns a transient 429 or 5xx, retry with exponential backoff and leave the SQS message unacknowledged until retry limits; permanent validation errors should be stored as `FAILED`.
- **Idempotency:** Use `source_event_id`, destination phone, and notification type uniqueness to avoid duplicate SMS sends when SQS redelivers.
- **Data ownership boundary:** This component must only write `notification_deliveries`; it must never update meal, participant, receipt, submission, matching, allocation, or payment tables directly—use the Meal API internal participant-status endpoint for `contact_status` only.
- **Security surface:** Requires Twilio credentials; never log `TWILIO_AUTH_TOKEN`, full phone numbers, SMS bodies containing payment links, or friend submission links.

#### Acceptance Criteria
Concrete, testable statements. An agent should write tests that verify each.

- [ ] A `FriendsContactRequestedEvent` with three participants creates three `notification_deliveries` rows and sends three SMS messages with friend submission links.
- [ ] A `PaymentRequestCreatedEvent` creates one `notification_deliveries` row and sends one SMS containing the Stripe payment URL.
- [ ] Redelivering the same event does not send duplicate SMS messages.
- [ ] Twilio 429/5xx responses trigger retry without marking the delivery `SENT`.
- [ ] Twilio permanent invalid-number responses mark delivery `FAILED` with an error message.

#### Agent Seed Prompt
A copy-paste prompt to boot a coding agent on this component. Include all context the agent needs; reference Section 4 by name.

> You are building **Notification Service** for the **MealSplit** system.
>
> **What to build:** Build a TypeScript SQS worker that consumes friend-contact and payment-notification events, sends SMS messages through Twilio, and records each delivery attempt in Postgres with idempotency protection.
>
> **You own:** `notification_deliveries`, consuming `sqs://friend-contact-queue`, and consuming `sqs://payment-notification-queue`.
>
> **You must expose:** no HTTP API.
>
> **You must consume:** `FriendsContactRequestedEvent` from `sqs://friend-contact-queue`; `PaymentRequestCreatedEvent` from `sqs://payment-notification-queue`; Twilio SMS API; Meal API `POST /internal/meals/{mealId}/participants/{participantId}/status` with `INTERNAL_API_BASE_URL` and `INTERNAL_API_TOKEN`.
>
> **Do not invent any new schemas.** All types are defined in the Shared Data Contract (Section 4 of the blueprint). Copy them exactly into your codebase.
>
> **Design constraints:**
> - Dependencies (must be running first): Postgres, SQS queues, Twilio credentials, `PUBLIC_APP_BASE_URL`, `INTERNAL_API_BASE_URL`, `INTERNAL_API_TOKEN`.
> - Latency target: at least 100 SMS messages/minute and SQS ack within 10 seconds after Twilio acceptance.
> - On downstream failure: retry Twilio 429/5xx with exponential backoff; store permanent failures as `FAILED`.
> - Idempotency: yes; enforce uniqueness using `source_event_id`, destination phone, and notification type.
> - Must never write directly to: `meals`, `participants`, `receipt_processing_jobs`, `receipt_items`, `friend_submissions`, `match_jobs`, `allocations`, `payment_requests` (Meal API callbacks only for `contact_status`).
> - Auth / secrets: needs Twilio SID/token and sender phone; never log auth token, full phone numbers, SMS bodies, submission links, or payment links.
>
> **Done when:** tests prove friend-contact SMS fanout, payment SMS send, redelivery idempotency, transient retry behavior, and permanent failure recording.

---

### Component: Receipt Processing Worker

**Stack:** Python / asyncio SQS Worker / boto3 / AWS Textract / Postgres  
**Owns:** `receipt_processing_jobs`, `receipt_items`, `sqs://receipt-processing-queue` consumer, `sqs://matching-receipt-analyzed-queue` publisher

#### What It Does
This component processes uploaded receipt images by reading them from S3, running OCR, extracting item names and costs, and persisting normalized receipt line items. It publishes a receipt analysis event once a reliable itemized list is available. It reports processing status back to the Meal API via the internal receipt status endpoint.

#### Exposes
Exactly what this component makes available to others. Use schema names from Section 4 — never define new schemas here.

- No synchronous HTTP API.
- Publishes `ReceiptAnalyzedEvent` → `sqs://matching-receipt-analyzed-queue` after OCR and item extraction complete.

#### Consumes
Exactly what this component depends on from others.

- Subscribes `ReceiptSubmittedEvent` from `sqs://receipt-processing-queue`
- Calls `POST /internal/meals/{mealId}/receipt-status` → `UpdateReceiptStatusRequest` → `UpdateReceiptStatusResponse`
- Reads receipt images from `s3://S3_RECEIPT_BUCKET/receipts/`
- Calls AWS Textract over HTTPS

#### Design & Performance Considerations
Per-component watch-outs an agent must account for while building. Cover:
- **Dependencies:** SQS, S3 receipt bucket, AWS Textract, Postgres, `INTERNAL_API_BASE_URL`, Meal API internal receipt-status route, and `INTERNAL_API_TOKEN` must exist before this worker can fully function.
- **Latency / throughput targets:** Process a typical single-page receipt in under 30 seconds p99; support at least 5 receipts/sec with horizontal workers.
- **Failure modes:** If S3 object is missing, mark job `FAILED` and call receipt-status update; if Textract throttles, retry with exponential backoff and visibility timeout extension.
- **Idempotency:** Use `source_event_id` uniqueness and `meal_id`/line-number uniqueness to avoid duplicate jobs and receipt items on redelivery.
- **Data ownership boundary:** This component must only write `receipt_processing_jobs` and `receipt_items`; it must never write meals directly and must update meal receipt status only through the internal API.
- **Security surface:** Requires AWS credentials and `INTERNAL_API_TOKEN`; never log raw receipt images, full OCR text at info level, or internal token.

#### Acceptance Criteria
Concrete, testable statements. An agent should write tests that verify each.

- [ ] Consuming `ReceiptSubmittedEvent` creates a `ReceiptProcessingJob`, downloads the receipt, extracts line items, stores `ReceiptItem` rows, and publishes one `ReceiptAnalyzedEvent`.
- [ ] Redelivering the same `ReceiptSubmittedEvent` does not duplicate receipt jobs, receipt items, or analyzed events.
- [ ] Missing S3 object marks the job `FAILED` and calls `POST /internal/meals/{mealId}/receipt-status` with failed status.
- [ ] Textract throttling is retried and does not lose the SQS message before retry exhaustion.
- [ ] The published `ReceiptAnalyzedEvent` total item cost is consistent with stored receipt items.

#### Agent Seed Prompt
A copy-paste prompt to boot a coding agent on this component. Include all context the agent needs; reference Section 4 by name.

> You are building **Receipt Processing Worker** for the **MealSplit** system.
>
> **What to build:** Build a Python SQS worker that consumes receipt submission events, downloads receipt images from S3, runs AWS Textract OCR, parses itemized receipt lines and totals, persists receipt processing jobs and receipt items, updates Meal API receipt status through the internal endpoint, and publishes receipt analysis events.
>
> **You own:** `receipt_processing_jobs`, `receipt_items`, consuming `sqs://receipt-processing-queue`, and publishing `sqs://matching-receipt-analyzed-queue`.
>
> **You must expose:** no HTTP API; publish `ReceiptAnalyzedEvent` after successful OCR and item extraction.
>
> **You must consume:** `ReceiptSubmittedEvent` from `sqs://receipt-processing-queue`; `POST /internal/meals/{mealId}/receipt-status` using `UpdateReceiptStatusRequest` and `UpdateReceiptStatusResponse`; S3 receipt objects; AWS Textract.
>
> **Do not invent any new schemas.** All types are defined in the Shared Data Contract (Section 4 of the blueprint). Copy them exactly into your codebase.
>
> **Design constraints:**
> - Dependencies (must be running first): SQS, S3 receipt bucket, AWS Textract, Postgres, Meal API internal base URL/token.
> - Latency target: p99 under 30 seconds per typical single-page receipt; at least 5 receipts/sec with horizontal scaling.
> - On downstream failure: retry Textract throttling with exponential backoff and visibility extension; mark missing S3 objects as failed.
> - Idempotency: yes; use `source_event_id` and `meal_id` plus line number uniqueness.
> - Must never touch: `meals`, `participants`, `notification_deliveries`, `friend_submissions`, `match_jobs`, `allocations`, `payment_requests`.
> - Auth / secrets: needs AWS credentials and `INTERNAL_API_TOKEN`; never log raw receipt images, full OCR text at info level, or internal token.
>
> **Done when:** tests prove event consumption, OCR parsing persistence, analyzed-event publishing, idempotency, missing-object failure, and Textract retry behavior.

---

### Component: Friend Voice Submission Service

**Stack:** TypeScript / Node.js / Fastify / Postgres / AWS SDK / Speech-to-Text Provider SDK  
**Owns:** `friend_submissions`, `s3://S3_AUDIO_BUCKET/audio/`, `sqs://matching-friend-transcribed-queue` publisher

#### What It Does
This component lets a friend open a browser link, request an audio upload URL, upload their spoken order, and finalize the submission. It sends the uploaded audio to a transcription provider, extracts normalized item phrases from the transcript, persists the submission, and publishes the result for matching. It is responsible for validating that a submission belongs to the given meal and participant.

#### Exposes
Exactly what this component makes available to others. Use schema names from Section 4 — never define new schemas here.

- `POST /friend-submissions/audio-upload-url` → accepts `CreateFriendAudioUploadUrlRequest` → returns `CreateFriendAudioUploadUrlResponse`
- `POST /friend-submissions/{submissionId}/complete` → accepts `CompleteFriendSubmissionRequest` → returns `CompleteFriendSubmissionResponse`
- Publishes `FriendOrderTranscribedEvent` → `sqs://matching-friend-transcribed-queue` after transcription completes

#### Consumes
Exactly what this component depends on from others.

- Writes and reads audio objects in `s3://S3_AUDIO_BUCKET/audio/`
- Calls speech-to-text provider over HTTPS
- Calls `POST /internal/meals/{mealId}/participants/{participantId}/status` on Meal API (`source: "friend-voice-submission-service"`) after submission/transcription milestones

#### Design & Performance Considerations
Per-component watch-outs an agent must account for while building. Cover:
- **Dependencies:** Postgres, S3 audio bucket, SQS queue, speech-to-text provider, `INTERNAL_API_BASE_URL`, `INTERNAL_API_TOKEN`, and browser routing must be configured before this service can function.
- **Latency / throughput targets:** Audio upload URL endpoint p99 under 250 ms; complete endpoint p99 under 10 seconds for short clips under 60 seconds.
- **Failure modes:** If transcription provider is down, mark submission `FAILED` after retries and return a response with `transcribed: false`; do not lose the audio object reference.
- **Idempotency:** Enforce one active submission per `mealId` and `participantId`; replaying complete for the same `submissionId` must not republish duplicate transcription events.
- **Data ownership boundary:** This component must only write `friend_submissions`; it must not write meals, participants, receipt items, match jobs, allocations, payment requests, or notifications—report `submission_status` through the Meal API internal participant endpoint only.
- **Security surface:** Friend submission links should be signed or time-bound; never log audio upload URLs, audio contents, transcripts at info level, full phone numbers, or `TRANSCRIPTION_API_KEY`.

#### Acceptance Criteria
Concrete, testable statements. An agent should write tests that verify each.

- [ ] `POST /friend-submissions/audio-upload-url` creates a `FriendSubmission` in `UPLOAD_PENDING` and returns a valid presigned audio upload URL.
- [ ] `POST /friend-submissions/{submissionId}/complete` transcribes uploaded audio, stores `transcript_text`, stores `normalized_requested_items`, and publishes one `FriendOrderTranscribedEvent`.
- [ ] Replaying complete for the same submission returns the existing terminal status and does not publish duplicate events.
- [ ] Missing audio object marks submission `FAILED` and returns `transcribed: false`.
- [ ] Transcription provider transient failures are retried before marking submission failed.

#### Agent Seed Prompt
A copy-paste prompt to boot a coding agent on this component. Include all context the agent needs; reference Section 4 by name.

> You are building **Friend Voice Submission Service** for the **MealSplit** system.
>
> **What to build:** Build a TypeScript Fastify service that creates presigned audio upload URLs for friends, records friend submissions, finalizes uploaded audio, calls a speech-to-text provider, extracts normalized ordered item names from transcripts, stores results, and publishes friend transcription events for matching.
>
> **You own:** `friend_submissions`, `s3://S3_AUDIO_BUCKET/audio/`, and publishing `sqs://matching-friend-transcribed-queue`.
>
> **You must expose:** `POST /friend-submissions/audio-upload-url` using `CreateFriendAudioUploadUrlRequest` and `CreateFriendAudioUploadUrlResponse`; `POST /friend-submissions/{submissionId}/complete` using `CompleteFriendSubmissionRequest` and `CompleteFriendSubmissionResponse`; publish `FriendOrderTranscribedEvent`.
>
> **You must consume:** S3 audio objects; the speech-to-text provider API; Meal API `POST /internal/meals/{mealId}/participants/{participantId}/status` with `INTERNAL_API_BASE_URL` and `INTERNAL_API_TOKEN`.
>
> **Do not invent any new schemas.** All types are defined in the Shared Data Contract (Section 4 of the blueprint). Copy them exactly into your codebase.
>
> **Design constraints:**
> - Dependencies (must be running first): Postgres, S3 audio bucket, SQS queue, speech-to-text provider, Meal API internal base URL/token, browser routing.
> - Latency target: p99 under 250 ms for upload URL endpoint; p99 under 10 seconds for completing clips under 60 seconds.
> - On downstream failure: retry transcription provider transient errors; mark failed and preserve audio key after retry exhaustion.
> - Idempotency: yes; one active submission per `mealId` and `participantId`, and no duplicate event publication on complete replay.
> - Must never write directly to: `meals`, `participants`, `notification_deliveries`, `receipt_processing_jobs`, `receipt_items`, `match_jobs`, `allocations`, `payment_requests` (Meal API callbacks only for `submission_status`).
> - Auth / secrets: signed or time-bound friend links; needs `TRANSCRIPTION_API_KEY`; never log audio URLs, audio contents, full transcripts at info level, or API keys.
>
> **Done when:** tests prove upload URL creation, audio completion, transcription persistence, event publishing, replay idempotency, missing audio failure, and transcription retry behavior.

---

### Component: Matching & Payment Service

**Stack:** Python / FastAPI / asyncio SQS Workers / Postgres / Stripe SDK  
**Owns:** `match_jobs`, `allocations`, `payment_requests`, `sqs://matching-receipt-analyzed-queue` consumer, `sqs://matching-friend-transcribed-queue` consumer, `sqs://payment-notification-queue` publisher, `sqs://payment-settled-queue` publisher

#### What It Does
This component correlates analyzed receipt items with friends’ transcribed order descriptions, creates per-person allocations, and turns each participant total into a Stripe payment request. It waits until receipt data and friend transcription data are available, or until the submission deadline has passed, then performs matching with deterministic idempotent writes. It handles Stripe webhooks and publishes settlement events.

#### Exposes
Exactly what this component makes available to others. Use schema names from Section 4 — never define new schemas here.

- `POST /webhooks/stripe` → accepts `StripeWebhookRequest` → returns `StripeWebhookResponse`
- Publishes `PaymentRequestCreatedEvent` → `sqs://payment-notification-queue` after creating a Stripe Checkout Session for a participant
- Publishes `PaymentSettledEvent` → `sqs://payment-settled-queue` after Stripe confirms payment settlement

#### Consumes
Exactly what this component depends on from others.

- Subscribes `ReceiptAnalyzedEvent` from `sqs://matching-receipt-analyzed-queue`
- Subscribes `FriendOrderTranscribedEvent` from `sqs://matching-friend-transcribed-queue`
- Calls `GET /internal/meals/{mealId}/context` → `GetMealContextRequest` → `GetMealContextResponse`
- Calls Stripe Checkout and webhook verification APIs/libraries

#### Design & Performance Considerations
Per-component watch-outs an agent must account for while building. Cover:
- **Dependencies:** Postgres, both matching SQS queues, payment notification queue, settlement queue, Meal API internal endpoint, and Stripe credentials must be available before this service can complete payment flow.
- **Latency / throughput targets:** Process matching for a meal with up to 20 participants and 100 receipt items in under 5 seconds p99 once all data is available; Stripe webhook response p99 under 500 ms.
- **Failure modes:** If Meal API context is down, keep match job `WAITING_FOR_DATA` and retry; if Stripe Checkout creation fails for one participant, mark that payment request `FAILED` without duplicating successful requests.
- **Idempotency:** Deduplicate consumed events by event ID, enforce one `MatchJob` per meal, one allocation per participant/item, and one payment request per participant/meal; Stripe webhook handling must be safe to replay.
- **Data ownership boundary:** This component must only write `match_jobs`, `allocations`, and `payment_requests`; it must not update meal or participant status directly and must communicate settlement through events.
- **Security surface:** Requires Stripe secret and webhook secret plus `INTERNAL_API_TOKEN`; verify Stripe signatures before processing; never log card data, Stripe secret keys, webhook secrets, payment links, or full phone numbers.

#### Acceptance Criteria
Concrete, testable statements. An agent should write tests that verify each.

- [ ] When receipt analysis and all participant transcriptions are available, the service creates one `MatchJob`, item allocations, one `PaymentRequest` per participant with a positive amount, and publishes one `PaymentRequestCreatedEvent` per payment request.
- [ ] If the submission deadline has passed with missing friend submissions, matching proceeds using available submissions and allocates unmatched shared costs according to documented deterministic rules.
- [ ] Replaying `ReceiptAnalyzedEvent` or `FriendOrderTranscribedEvent` does not duplicate match jobs, allocations, payment requests, or payment notification events.
- [ ] Stripe Checkout creation failure for one participant records a failed payment request while preserving successful payment requests for others.
- [ ] `POST /webhooks/stripe` rejects invalid signatures and returns success without duplicating settlement updates when the same valid webhook is replayed.
- [ ] A successful Stripe payment updates the relevant `PaymentRequest` to `PAID` and publishes exactly one `PaymentSettledEvent`.

#### Agent Seed Prompt
A copy-paste prompt to boot a coding agent on this component. Include all context the agent needs; reference Section 4 by name.

> You are building **Matching & Payment Service** for the **MealSplit** system.
>
> **What to build:** Build a Python FastAPI service with SQS workers that consumes receipt analysis and friend transcription events, calls the Meal API internal context endpoint, correlates ordered items to receipt items, creates deterministic allocations and Stripe Checkout payment requests, publishes payment notification events, accepts Stripe webhooks, updates payment settlement state, and publishes settlement events.
>
> **You own:** `match_jobs`, `allocations`, `payment_requests`, consuming `sqs://matching-receipt-analyzed-queue`, consuming `sqs://matching-friend-transcribed-queue`, publishing `sqs://payment-notification-queue`, and publishing `sqs://payment-settled-queue`.
>
> **You must expose:** `POST /webhooks/stripe` using `StripeWebhookRequest` and `StripeWebhookResponse`; publish `PaymentRequestCreatedEvent`; publish `PaymentSettledEvent`.
>
> **You must consume:** `ReceiptAnalyzedEvent` from `sqs://matching-receipt-analyzed-queue`; `FriendOrderTranscribedEvent` from `sqs://matching-friend-transcribed-queue`; `GET /internal/meals/{mealId}/context` using `GetMealContextRequest` and `GetMealContextResponse`; Stripe Checkout and webhook verification.
>
> **Do not invent any new schemas.** All types are defined in the Shared Data Contract (Section 4 of the blueprint). Copy them exactly into your codebase.
>
> **Design constraints:**
> - Dependencies (must be running first): Postgres, matching SQS queues, payment notification queue, settlement queue, Meal API internal endpoint, Stripe credentials.
> - Latency target: p99 under 5 seconds to match a meal with up to 20 participants and 100 receipt items; webhook p99 under 500 ms.
> - On downstream failure: retry Meal API context calls and keep job waiting; record failed Stripe payment request for participant-specific Stripe failures without rolling back successful participants.
> - Idempotency: yes; dedupe events, one match job per meal, one allocation per participant/item, one payment request per participant/meal, and replay-safe Stripe webhook processing.
> - Must never touch: `meals`, `participants`, `notification_deliveries`, `receipt_processing_jobs`, `receipt_items`, `friend_submissions`.
> - Auth / secrets: needs Stripe secret, Stripe webhook secret, and `INTERNAL_API_TOKEN`; verify webhook signatures; never log payment links, card data, full phone numbers, or secrets.
>
> **Done when:** tests prove full matching/payment creation, deadline fallback matching, event replay idempotency, partial Stripe failure handling, webhook signature rejection, webhook replay safety, and settlement-event publishing.

---

## 6. Key Technical Considerations
1. **Workflow Consistency** Use SQS at-least-once delivery with database uniqueness constraints so every component can tolerate duplicate events without duplicate user-visible actions.
2. **Data Ownership** Components may only write their owned tables, and cross-domain reads must happen through events or documented APIs to keep independent implementation safe.
3. **PII Protection** Phone numbers, receipts, transcripts, audio, SMS links, and payment links are sensitive and must be redacted from logs and protected with least-privilege IAM.
4. **Human Timing Variability** Matching must support both all-friends-submitted and deadline-expired paths because some participants will never submit audio.
5. **Payment Safety** Stripe webhooks must be signature-verified and replay-safe before marking payment requests paid or emitting settlement events.
6. **OCR and Transcription Quality** Low-confidence receipt items or transcripts should still be stored with confidence scores so matching can use deterministic fallbacks instead of failing silently.
7. **Scalability** Receipt OCR, SMS sending, voice transcription, and matching are isolated workers behind SQS queues, allowing horizontal scaling of expensive or bursty stages.
8. **Failure Recovery** Durable persisted states plus event replay let operators re-drive failed receipt, transcription, notification, or payment stages without manual database edits.
9. **Cost Control** S3 presigned uploads avoid routing media through app servers, while SQS workers can be autoscaled to control Textract, transcription, and Stripe/Twilio call volume.
10. **Security Boundaries** Internal APIs require a shared service token, public friend links should be signed and time-bound, and all secrets must come from environment variables or a secret manager.
