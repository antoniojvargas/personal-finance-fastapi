import { describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../api/keys';
import type { RealtimeMessage, TransactionEventPayload } from '../../hooks/useRealtime';
import {
  extractTransactionEvent,
  invalidateForRealtimeEvent,
  invalidateLedgerQueries,
  LEDGER_RECONNECT_KEYS,
  REALTIME_INVALIDATION_MAP,
  resolveInvalidationKeys,
} from '../handlers';

const baseTransactionPayload: TransactionEventPayload = {
  transaction_id: 'txn-1',
  account_id: 'acc-1',
  booked_on: '2026-01-15',
  amount_minor: -2500,
  description: 'Café',
  category_id: 'cat-1',
  notes: null,
};

const expectedLedgerKeys = [
  queryKeys.transactions.root(),
  queryKeys.accounts.root(),
  queryKeys.budgets.root(),
  queryKeys.reports.root(),
];

describe('realtime/handlers', () => {
  describe('extractTransactionEvent', () => {
    it.each(['transaction.created', 'transaction.updated', 'transaction.deleted'] as const)(
      'extracts direct %s event',
      eventType => {
        const message: RealtimeMessage = {
          type: eventType,
          payload: baseTransactionPayload,
        };
        expect(extractTransactionEvent(message)).toEqual({
          eventType,
          payload: baseTransactionPayload,
        });
      }
    );

    it('extracts transaction event wrapped in ledger_update', () => {
      const message: RealtimeMessage = {
        type: 'ledger_update',
        payload: { ...baseTransactionPayload, type: 'transaction.updated' },
      };
      expect(extractTransactionEvent(message)).toEqual({
        eventType: 'transaction.updated',
        payload: { ...baseTransactionPayload, type: 'transaction.updated' },
      });
    });

    it('returns null for raw ledger_update, missing transaction_id, or unrelated events', () => {
      expect(
        extractTransactionEvent({ type: 'ledger_update', payload: { raw: 'oops' } })
      ).toBeNull();
      expect(
        extractTransactionEvent({
          type: 'ledger_update',
          payload: { type: 'transaction.created' },
        })
      ).toBeNull();
      expect(
        extractTransactionEvent({
          type: 'transaction.created',
          payload: { ...baseTransactionPayload, transaction_id: undefined as unknown as string },
        })
      ).toBeNull();
      expect(
        extractTransactionEvent({ type: 'notification', payload: { hello: 'world' } })
      ).toBeNull();
    });
  });

  describe('REALTIME_INVALIDATION_MAP and resolveInvalidationKeys', () => {
    it.each(['transaction.created', 'transaction.updated', 'transaction.deleted'] as const)(
      'maps %s to transactions, accounts, budgets, and reports roots',
      eventType => {
        expect(REALTIME_INVALIDATION_MAP[eventType]()).toEqual(expectedLedgerKeys);
        expect(
          resolveInvalidationKeys({ type: eventType, payload: baseTransactionPayload })
        ).toEqual(expectedLedgerKeys);
        expect(
          resolveInvalidationKeys({
            type: 'ledger_update',
            payload: { ...baseTransactionPayload, type: eventType },
          })
        ).toEqual(expectedLedgerKeys);
      }
    );

    it.each(['pending', 'running'])(
      'returns no keys for non-terminal import_progress status %s',
      status => {
        const message: RealtimeMessage = {
          type: 'import_progress',
          payload: {
            job_id: 'job-42',
            status,
            total: 10,
            processed: 3,
            inserted: 3,
            duplicates: 0,
            errors_count: 0,
          },
        };
        expect(resolveInvalidationKeys(message)).toEqual([]);
      }
    );

    it.each(['done', 'failed'])(
      'invalidates import detail key for terminal import_progress status %s',
      status => {
        const message: RealtimeMessage = {
          type: 'import_progress',
          payload: {
            job_id: 'job-42',
            status,
            total: 10,
            processed: 10,
            inserted: 8,
            duplicates: 2,
            errors_count: 0,
          },
        };
        expect(resolveInvalidationKeys(message)).toEqual([queryKeys.imports.detail('job-42')]);
      }
    );

    it('returns no keys for notification and unrecognized ledger_update payloads', () => {
      expect(resolveInvalidationKeys({ type: 'notification', payload: {} })).toEqual([]);
      expect(resolveInvalidationKeys({ type: 'ledger_update', payload: { raw: 'bad' } })).toEqual(
        []
      );
    });
  });

  describe('invalidateForRealtimeEvent', () => {
    it('calls queryClient.invalidateQueries with each resolved key', () => {
      const invalidateQueries = vi.fn().mockResolvedValue(undefined);
      invalidateForRealtimeEvent(
        { invalidateQueries },
        {
          type: 'ledger_update',
          payload: { ...baseTransactionPayload, type: 'transaction.created' },
        }
      );

      expect(invalidateQueries).toHaveBeenCalledTimes(expectedLedgerKeys.length);
      for (const expectedKey of expectedLedgerKeys) {
        expect(invalidateQueries).toHaveBeenCalledWith({ queryKey: expectedKey });
      }
    });

    it('does not call queryClient.invalidateQueries when event maps to no keys', () => {
      const invalidateQueries = vi.fn().mockResolvedValue(undefined);
      invalidateForRealtimeEvent(
        { invalidateQueries },
        { type: 'notification', payload: { info: true } }
      );
      expect(invalidateQueries).not.toHaveBeenCalled();
    });
  });

  describe('invalidateLedgerQueries', () => {
    it('invalidates every configured ledger reconnect root', () => {
      const invalidateQueries = vi.fn().mockResolvedValue(undefined);
      invalidateLedgerQueries({ invalidateQueries });

      expect(invalidateQueries).toHaveBeenCalledTimes(LEDGER_RECONNECT_KEYS.length);
      for (const getKey of LEDGER_RECONNECT_KEYS) {
        expect(invalidateQueries).toHaveBeenCalledWith({ queryKey: getKey() });
      }
    });
  });
});
