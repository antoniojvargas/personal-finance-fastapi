/** Generated from backend/realtime.schema.json. Do not edit manually. */

/**
 * Root JSON Schema wrapper for any server-to-client /api/ws message.
 */
export type RealtimeMessage = ImportProgressMessage | LedgerUpdateMessage | NotificationMessage;
export type Duplicates = number;
export type ErrorsCount = number;
export type Inserted = number;
export type JobId = string;
export type Processed = number;
export type Status = 'pending' | 'running' | 'done' | 'failed';
export type Total = number;
export type Type = 'import_progress';
export type Payload = LedgerEventPayload | RawPayload;
export type AccountId = string;
export type AmountMajor = string;
export type AmountMinor = number;
export type BookedOn = string;
export type CategoryId = string | null;
export type Currency = string;
export type Description = string;
export type Notes = string | null;
export type TransactionId = string;
export type Type1 = 'transaction.created' | 'transaction.updated' | 'transaction.deleted';
export type UserId = string;
export type Raw = string;
export type Type2 = 'ledger_update';
export type Type3 = 'notification';

/**
 * WebSocket envelope for CSV import progress updates.
 */
export interface ImportProgressMessage {
  payload: ImportProgressPayload;
  type: Type;
}
/**
 * Progress payload published by the arq worker on import:{user_id}.
 */
export interface ImportProgressPayload {
  duplicates: Duplicates;
  errors_count: ErrorsCount;
  inserted: Inserted;
  job_id: JobId;
  processed: Processed;
  status: Status;
  total: Total;
}
/**
 * WebSocket envelope for real-time ledger updates.
 */
export interface LedgerUpdateMessage {
  payload: Payload;
  type: Type2;
}
/**
 * Domain payload published by RedisEventPublisher on ledger:{user_id}.
 */
export interface LedgerEventPayload {
  account_id: AccountId;
  amount_major: AmountMajor;
  amount_minor: AmountMinor;
  booked_on: BookedOn;
  category_id?: CategoryId;
  currency: Currency;
  description: Description;
  notes?: Notes;
  transaction_id: TransactionId;
  type: Type1;
  user_id: UserId;
}
/**
 * Fallback payload when a Redis message cannot be decoded as JSON.
 */
export interface RawPayload {
  raw: Raw;
}
/**
 * Fallback WebSocket envelope for unrecognized Redis channels.
 */
export interface NotificationMessage {
  payload: Payload1;
  type: Type3;
}
export interface Payload1 {
  [k: string]: unknown;
}
