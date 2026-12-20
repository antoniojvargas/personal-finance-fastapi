import { useEffect, useRef, useState } from 'react';

export type RealtimeStatus =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'disconnected';

export interface ImportProgressPayload {
  job_id: string;
  status: string;
  total: number;
  processed: number;
  inserted: number;
  duplicates: number;
  errors_count: number;
}

export type TransactionEventType =
  | 'transaction.created'
  | 'transaction.updated'
  | 'transaction.deleted';

export interface TransactionEventPayload {
  type?: TransactionEventType;
  user_id?: string;
  transaction_id: string;
  account_id: string;
  booked_on: string;
  amount_minor: number;
  amount_major?: string;
  description: string;
  category_id: string | null;
  notes: string | null;
  currency?: string;
}

export type RealtimeMessage =
  | { type: 'import_progress'; payload: ImportProgressPayload }
  | { type: 'ledger_update'; payload: Record<string, unknown> }
  | { type: TransactionEventType; payload: TransactionEventPayload }
  | { type: 'notification'; payload: Record<string, unknown> };

export interface UseRealtimeOptions {
  enabled?: boolean;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onMessage?: (message: RealtimeMessage) => void;
  onReconnect?: () => void;
}

export interface UseRealtimeResult {
  status: RealtimeStatus;
  lastMessage: RealtimeMessage | null;
}

export interface BackoffOptions {
  baseDelayMs?: number;
  maxDelayMs?: number;
  random?: () => number;
}

const DEFAULT_BASE_DELAY_MS = 1000;
const DEFAULT_MAX_DELAY_MS = 30_000;
const NORMAL_CLOSE_CODE = 1000;

/**
 * Computes exponential backoff delay with jitter (between 50% and 100% of capped delay).
 */
export function computeReconnectDelay(attempt: number, options: BackoffOptions = {}): number {
  const baseDelayMs = options.baseDelayMs ?? DEFAULT_BASE_DELAY_MS;
  const maxDelayMs = options.maxDelayMs ?? DEFAULT_MAX_DELAY_MS;
  const random = options.random ?? Math.random;

  const safeAttempt = Math.max(0, attempt);
  const exponential = Math.min(maxDelayMs, baseDelayMs * 2 ** safeAttempt);
  const jitterFactor = 0.5 + random() * 0.5;
  return Math.round(exponential * jitterFactor);
}

function resolveWebSocketUrl(): string {
  if (typeof window === 'undefined') {
    return 'ws://localhost/api/ws';
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const host = window.location.host || 'localhost';
  return `${protocol}//${host}/api/ws`;
}

function isRealtimeMessage(value: unknown): value is RealtimeMessage {
  if (typeof value !== 'object' || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    (record.type === 'import_progress' ||
      record.type === 'ledger_update' ||
      record.type === 'transaction.created' ||
      record.type === 'transaction.updated' ||
      record.type === 'transaction.deleted' ||
      record.type === 'notification') &&
    typeof record.payload === 'object' &&
    record.payload !== null
  );
}

// eslint-disable-next-line no-unused-vars -- parameter name documents the listener signature
type MessageListener = (message: RealtimeMessage) => void;
// eslint-disable-next-line no-unused-vars -- parameter name documents the listener signature
type StatusListener = (status: RealtimeStatus) => void;
type ReconnectListener = () => void;

// eslint-disable-next-line no-unused-vars -- parameter name documents factory signature
type WebSocketFactory = (url: string) => WebSocket;

const defaultWebSocketFactory: WebSocketFactory = url => new WebSocket(url);

class SharedRealtimeManager {
  private socket: WebSocket | null = null;
  private refCount = 0;
  private attempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private status: RealtimeStatus = 'idle';
  private lastMessage: RealtimeMessage | null = null;
  private wasReconnecting = false;
  private messageListeners = new Set<MessageListener>();
  private statusListeners = new Set<StatusListener>();
  private reconnectListeners = new Set<ReconnectListener>();
  private socketFactory: WebSocketFactory = defaultWebSocketFactory;

  setSocketFactory(factory: WebSocketFactory): void {
    this.socketFactory = factory;
  }

  getStatus(): RealtimeStatus {
    return this.status;
  }

  getLastMessage(): RealtimeMessage | null {
    return this.lastMessage;
  }

  getRefCount(): number {
    return this.refCount;
  }

  subscribe(
    onStatus: StatusListener,
    onMessage?: MessageListener,
    onReconnect?: ReconnectListener
  ): () => void {
    this.statusListeners.add(onStatus);
    if (onMessage) {
      this.messageListeners.add(onMessage);
    }
    if (onReconnect) {
      this.reconnectListeners.add(onReconnect);
    }

    this.refCount += 1;
    if (this.refCount === 1) {
      this.connect();
    } else {
      onStatus(this.status);
    }

    let unsubscribed = false;
    return () => {
      if (unsubscribed) return;
      unsubscribed = true;

      this.statusListeners.delete(onStatus);
      if (onMessage) {
        this.messageListeners.delete(onMessage);
      }
      if (onReconnect) {
        this.reconnectListeners.delete(onReconnect);
      }

      this.refCount = Math.max(0, this.refCount - 1);
      if (this.refCount === 0) {
        this.disconnect();
      }
    };
  }

  reset(): void {
    this.clearReconnectTimer();
    if (this.socket) {
      this.socket.onopen = null;
      this.socket.onmessage = null;
      this.socket.onerror = null;
      this.socket.onclose = null;
      if (
        this.socket.readyState === WebSocket.OPEN ||
        this.socket.readyState === WebSocket.CONNECTING
      ) {
        this.socket.close(NORMAL_CLOSE_CODE, 'Reset');
      }
      this.socket = null;
    }
    this.refCount = 0;
    this.attempt = 0;
    this.wasReconnecting = false;
    this.status = 'idle';
    this.lastMessage = null;
    this.messageListeners.clear();
    this.statusListeners.clear();
    this.reconnectListeners.clear();
    this.socketFactory = defaultWebSocketFactory;
  }

  private setStatus(nextStatus: RealtimeStatus): void {
    if (this.status === nextStatus) return;
    this.status = nextStatus;
    for (const listener of this.statusListeners) {
      listener(nextStatus);
    }
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private connect(): void {
    if (typeof WebSocket === 'undefined') {
      this.setStatus('disconnected');
      return;
    }
    if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.clearReconnectTimer();
    this.setStatus(this.attempt > 0 ? 'reconnecting' : 'connecting');

    let ws: WebSocket;
    try {
      ws = this.socketFactory(resolveWebSocketUrl());
    } catch {
      this.scheduleReconnect();
      return;
    }

    this.socket = ws;

    ws.onopen = () => {
      if (this.socket !== ws) return;
      const didReconnect = this.wasReconnecting;
      this.attempt = 0;
      this.wasReconnecting = false;
      this.setStatus('connected');
      if (didReconnect) {
        for (const listener of this.reconnectListeners) {
          listener();
        }
      }
    };

    ws.onmessage = event => {
      if (this.socket !== ws) return;
      if (typeof event.data !== 'string') return;
      try {
        const parsed: unknown = JSON.parse(event.data);
        if (!isRealtimeMessage(parsed)) return;
        this.lastMessage = parsed;
        for (const listener of this.messageListeners) {
          listener(parsed);
        }
      } catch {
        // Ignore malformed JSON frames
      }
    };

    ws.onerror = () => {
      // onclose will follow and trigger backoff reconnection if still subscribed
    };

    ws.onclose = () => {
      if (this.socket !== ws) return;
      this.socket = null;
      if (this.refCount > 0) {
        this.scheduleReconnect();
      } else {
        this.setStatus('disconnected');
      }
    };
  }

  private scheduleReconnect(): void {
    if (this.refCount <= 0) {
      this.setStatus('disconnected');
      return;
    }
    this.clearReconnectTimer();
    const delayMs = computeReconnectDelay(this.attempt);
    this.attempt += 1;
    this.wasReconnecting = true;
    this.setStatus('reconnecting');
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (this.refCount > 0) {
        this.connect();
      }
    }, delayMs);
  }

  private disconnect(): void {
    this.clearReconnectTimer();
    this.attempt = 0;
    this.wasReconnecting = false;
    const ws = this.socket;
    this.socket = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
        ws.close(NORMAL_CLOSE_CODE, 'No active subscribers');
      }
    }
    this.setStatus('disconnected');
  }
}

const realtimeManager = new SharedRealtimeManager();

/**
 * Test helper to inject a mock WebSocket factory without mutating globalThis.WebSocket.
 */
export function setRealtimeWebSocketFactory(factory: WebSocketFactory): void {
  realtimeManager.setSocketFactory(factory);
}

/**
 * Test helper to reset the shared WebSocket singleton between test runs.
 */
export function resetRealtimeManager(): void {
  realtimeManager.reset();
}

/**
 * Subscribes to the application's single shared WebSocket connection (/api/ws).
 * Uses reference counting to open on first subscriber and close on last unmount,
 * with exponential backoff + jitter reconnection while subscribers remain active.
 */
export function useRealtime(options: UseRealtimeOptions = {}): UseRealtimeResult {
  const { enabled = true, onMessage, onReconnect } = options;
  const onMessageRef = useRef(onMessage);
  const onReconnectRef = useRef(onReconnect);
  const [status, setStatus] = useState<RealtimeStatus>(() =>
    enabled ? realtimeManager.getStatus() : 'idle'
  );
  const [lastMessage, setLastMessage] = useState<RealtimeMessage | null>(null);

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    onReconnectRef.current = onReconnect;
  }, [onReconnect]);

  useEffect(() => {
    if (!enabled) {
      return undefined;
    }

    const unsubscribe = realtimeManager.subscribe(
      nextStatus => {
        setStatus(nextStatus);
      },
      message => {
        setLastMessage(message);
        onMessageRef.current?.(message);
      },
      () => {
        onReconnectRef.current?.();
      }
    );

    return () => {
      unsubscribe();
    };
  }, [enabled]);

  return {
    status: enabled ? status : 'idle',
    lastMessage,
  };
}
