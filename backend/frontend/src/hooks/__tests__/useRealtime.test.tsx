import { act, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  computeReconnectDelay,
  resetRealtimeManager,
  setRealtimeWebSocketFactory,
  useRealtime,
  type RealtimeMessage,
  type RealtimeStatus,
} from '../useRealtime';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  url: string;
  readyState = MockWebSocket.CONNECTING;
  onopen: WebSocket['onopen'] = null;
  onmessage: WebSocket['onmessage'] = null;
  onerror: WebSocket['onerror'] = null;
  onclose: WebSocket['onclose'] = null;
  closedWith: { code?: number; reason?: string } | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  open(): void {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.call(this as unknown as WebSocket, new Event('open'));
  }

  emitMessage(data: unknown): void {
    this.onmessage?.call(
      this as unknown as WebSocket,
      new MessageEvent('message', { data: JSON.stringify(data) })
    );
  }

  drop(): void {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.call(
      this as unknown as WebSocket,
      new CloseEvent('close', { code: 1006, wasClean: false })
    );
  }

  close(code?: number, reason?: string): void {
    this.closedWith = { code, reason };
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.call(
      this as unknown as WebSocket,
      new CloseEvent('close', { code: code ?? 1000, reason: reason ?? '' })
    );
  }
}

const mounted: Array<{ root: ReturnType<typeof createRoot>; container: HTMLElement }> = [];

function mount(element: ReactElement) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => {
    root.render(element);
  });
  const entry = { root, container };
  mounted.push(entry);
  return {
    container,
    unmount: () => {
      const idx = mounted.indexOf(entry);
      if (idx !== -1) mounted.splice(idx, 1);
      act(() => {
        root.unmount();
      });
      container.remove();
    },
  };
}

function RealtimeConsumer({
  onMessage,
  onStatus,
}: {
  // eslint-disable-next-line no-unused-vars -- parameter name documents callback
  onMessage?: (msg: RealtimeMessage) => void;
  // eslint-disable-next-line no-unused-vars -- parameter name documents callback
  onStatus?: (status: RealtimeStatus) => void;
}) {
  const { status, lastMessage } = useRealtime({ onMessage });
  onStatus?.(status);
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="last">{lastMessage?.type ?? 'none'}</span>
    </div>
  );
}

beforeEach(() => {
  MockWebSocket.instances = [];
  resetRealtimeManager();
  setRealtimeWebSocketFactory(url => new MockWebSocket(url) as unknown as WebSocket);
});

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
  resetRealtimeManager();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('computeReconnectDelay', () => {
  it('applies exponential backoff with jitter and caps at maxDelayMs', () => {
    expect(
      computeReconnectDelay(0, { baseDelayMs: 1000, maxDelayMs: 30_000, random: () => 0 })
    ).toBe(500);
    expect(
      computeReconnectDelay(0, { baseDelayMs: 1000, maxDelayMs: 30_000, random: () => 1 })
    ).toBe(1000);
    expect(
      computeReconnectDelay(1, { baseDelayMs: 1000, maxDelayMs: 30_000, random: () => 0.5 })
    ).toBe(1500);
    expect(
      computeReconnectDelay(2, { baseDelayMs: 1000, maxDelayMs: 30_000, random: () => 1 })
    ).toBe(4000);
    expect(
      computeReconnectDelay(10, { baseDelayMs: 1000, maxDelayMs: 30_000, random: () => 1 })
    ).toBe(30_000);
    expect(
      computeReconnectDelay(10, { baseDelayMs: 1000, maxDelayMs: 30_000, random: () => 0 })
    ).toBe(15_000);
  });
});

describe('useRealtime', () => {
  it('shares a single WebSocket via reference counting and closes only when the last consumer unmounts', () => {
    const receivedA: RealtimeMessage[] = [];
    const receivedB: RealtimeMessage[] = [];

    const first = mount(<RealtimeConsumer onMessage={msg => receivedA.push(msg)} />);
    const second = mount(<RealtimeConsumer onMessage={msg => receivedB.push(msg)} />);

    expect(MockWebSocket.instances).toHaveLength(1);
    expect(MockWebSocket.instances[0].url).toMatch(/\/api\/ws$/);

    act(() => {
      MockWebSocket.instances[0].open();
    });

    expect(first.container.querySelector('[data-testid="status"]')?.textContent).toBe('connected');
    expect(second.container.querySelector('[data-testid="status"]')?.textContent).toBe('connected');

    act(() => {
      MockWebSocket.instances[0].emitMessage({
        type: 'import_progress',
        payload: {
          job_id: 'job-1',
          status: 'running',
          total: 10,
          processed: 5,
          inserted: 5,
          duplicates: 0,
          errors_count: 0,
        },
      });
    });

    expect(receivedA).toHaveLength(1);
    expect(receivedB).toHaveLength(1);

    // Unmounting first consumer must keep the shared connection alive
    first.unmount();
    expect(MockWebSocket.instances[0].closedWith).toBeNull();
    expect(MockWebSocket.instances[0].readyState).toBe(MockWebSocket.OPEN);

    // Unmounting last consumer closes the shared WebSocket cleanly
    second.unmount();
    expect(MockWebSocket.instances[0].closedWith?.code).toBe(1000);
  });

  it('reconnects with exponential backoff and jitter on unexpected close, and resets backoff after reconnect', () => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(1); // deterministic upper bound: 1000ms, 2000ms, ...

    const mountedConsumer = mount(<RealtimeConsumer />);
    expect(MockWebSocket.instances).toHaveLength(1);

    act(() => {
      MockWebSocket.instances[0].open();
    });
    expect(mountedConsumer.container.querySelector('[data-testid="status"]')?.textContent).toBe(
      'connected'
    );

    // First drop -> schedules reconnect in 1000ms
    act(() => {
      MockWebSocket.instances[0].drop();
    });
    expect(mountedConsumer.container.querySelector('[data-testid="status"]')?.textContent).toBe(
      'reconnecting'
    );

    act(() => {
      vi.advanceTimersByTime(999);
    });
    expect(MockWebSocket.instances).toHaveLength(1);

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(MockWebSocket.instances).toHaveLength(2);

    // Second drop before opening -> schedules reconnect in 2000ms
    act(() => {
      MockWebSocket.instances[1].drop();
    });
    act(() => {
      vi.advanceTimersByTime(1999);
    });
    expect(MockWebSocket.instances).toHaveLength(2);

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(MockWebSocket.instances).toHaveLength(3);

    // Third socket opens -> status connected and backoff resets back to 1000ms
    act(() => {
      MockWebSocket.instances[2].open();
    });
    expect(mountedConsumer.container.querySelector('[data-testid="status"]')?.textContent).toBe(
      'connected'
    );

    act(() => {
      MockWebSocket.instances[2].drop();
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(MockWebSocket.instances).toHaveLength(4);
  });

  it('ignores malformed JSON frames and triggers onReconnect only after a dropped connection', () => {
    vi.useFakeTimers();
    vi.spyOn(Math, 'random').mockReturnValue(1);
    const onMessage = vi.fn();
    const onReconnect = vi.fn();

    function Harness() {
      useRealtime({ onMessage, onReconnect });
      return null;
    }

    mount(<Harness />);

    act(() => {
      MockWebSocket.instances[0].open();
    });
    expect(onReconnect).not.toHaveBeenCalled();

    // Send malformed JSON frame directly
    act(() => {
      MockWebSocket.instances[0].onmessage?.call(
        MockWebSocket.instances[0] as unknown as WebSocket,
        new MessageEvent('message', { data: '{invalid-json' })
      );
    });
    expect(onMessage).not.toHaveBeenCalled();

    // Drop and reconnect -> onReconnect fires once
    act(() => {
      MockWebSocket.instances[0].drop();
    });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    act(() => {
      MockWebSocket.instances[1].open();
    });

    expect(onReconnect).toHaveBeenCalledTimes(1);
  });

  it('does not open a WebSocket when enabled is false and reports idle status', () => {
    function DisabledHarness() {
      const { status, lastMessage } = useRealtime({ enabled: false });
      return (
        <div>
          <span data-testid="status">{status}</span>
          <span data-testid="last">{lastMessage?.type ?? 'none'}</span>
        </div>
      );
    }

    const rendered = mount(<DisabledHarness />);
    expect(MockWebSocket.instances).toHaveLength(0);
    expect(rendered.container.querySelector('[data-testid="status"]')?.textContent).toBe('idle');
    expect(rendered.container.querySelector('[data-testid="last"]')?.textContent).toBe('none');
  });

  it('ignores non-string frames, unknown message types, and non-object payloads', () => {
    const onMessage = vi.fn();
    mount(<RealtimeConsumer onMessage={onMessage} />);

    act(() => {
      MockWebSocket.instances[0].open();
      MockWebSocket.instances[0].onmessage?.call(
        MockWebSocket.instances[0] as unknown as WebSocket,
        new MessageEvent('message', { data: new Uint8Array([1, 2, 3]) })
      );
      MockWebSocket.instances[0].emitMessage({ type: 'unknown_type', payload: {} });
      MockWebSocket.instances[0].emitMessage({ type: 'ledger_update', payload: 'not-an-object' });
      MockWebSocket.instances[0].emitMessage({ type: 'ledger_update', payload: null });
    });

    expect(onMessage).not.toHaveBeenCalled();
  });

  it('accepts every supported envelope type and updates callback without reconnecting', () => {
    const callsA: string[] = [];
    const callsB: string[] = [];
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    mounted.push({ root, container });

    act(() => {
      root.render(<RealtimeConsumer onMessage={msg => callsA.push(msg.type)} />);
    });
    act(() => {
      MockWebSocket.instances[0].open();
    });

    // Re-render with a new callback reference: must not open a second WebSocket
    act(() => {
      root.render(<RealtimeConsumer onMessage={msg => callsB.push(msg.type)} />);
    });
    expect(MockWebSocket.instances).toHaveLength(1);

    const types = [
      'import_progress',
      'ledger_update',
      'transaction.created',
      'transaction.updated',
      'transaction.deleted',
      'notification',
    ] as const;

    for (const type of types) {
      act(() => {
        MockWebSocket.instances[0].emitMessage({ type, payload: {} });
      });
      expect(container.querySelector('[data-testid="last"]')?.textContent).toBe(type);
    }

    expect(callsA).toEqual([]);
    expect(callsB).toEqual(types);
  });
});
