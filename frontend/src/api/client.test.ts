import assert from 'node:assert/strict';
import { test } from 'node:test';
import { api, ApiError } from './client.ts';

const user = {
  id: 'synthetic-id',
  email: 'demo@example.com',
  role: 'CUSTOMER',
  status: 'ACTIVE',
  created_at: '2026-12-02T00:00:00Z',
};

test('registration sends the backend contract without retaining credentials', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/auth/register');
    assert.equal(options.method, 'POST');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.credentials, 'same-origin');
    assert.deepEqual(JSON.parse(options.body as string), { email: user.email, password: 'Ab9!xy' });
    return Response.json(user, { status: 201 });
  });
  assert.deepEqual(await api.register({ email: user.email, password: 'Ab9!xy' }), user);
});

test('protected requests use a Bearer header and never put tokens in URLs', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/users/me');
    assert.equal(
      (options.headers as Record<string, string>).Authorization,
      'Bearer synthetic-token',
    );
    assert.equal(options.body, undefined);
    return Response.json(user);
  });
  assert.deepEqual(await api.me('synthetic-token'), user);
});

test('internal server details are not shown to the user', async (t) => {
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ detail: 'private-database-detail' }, { status: 503 }),
  );
  await assert.rejects(api.me('synthetic-token'), (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 503);
    assert.ok(!error.message.includes('private-database-detail'));
    return true;
  });
});

test('network failures are presented as a connection error', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => {
    throw new TypeError('fetch failed');
  });
  await assert.rejects(
    api.login({ email: user.email, password: 'Ab9!xy' }),
    (error: unknown) => error instanceof ApiError && error.status === 0,
  );
});

test('session endpoints include same-origin cookies and the CSRF request marker', async (t) => {
  const paths: string[] = [];
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    paths.push(url);
    assert.equal(options.credentials, 'same-origin');
    assert.equal(options.method, 'POST');
    assert.equal((options.headers as Record<string, string>)['X-Flow-Request'], '1');
    return url.endsWith('/logout') ? new Response(null, { status: 204 }) : Response.json({});
  });
  await api.refresh();
  await api.logout();
  assert.deepEqual(paths, ['/api/v1/auth/refresh', '/api/v1/auth/logout']);
});

test('opening sends a stable idempotency header and only the currency', async (t) => {
  const { accountsApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/accounts');
    assert.equal(options.method, 'POST');
    assert.equal((options.headers as Record<string, string>)['Idempotency-Key'], 'same-key');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer private-token');
    assert.deepEqual(JSON.parse(options.body as string), { currency: 'KRW' });
    return Response.json({ id: 'account', balance: '0' }, { status: 201 });
  });
  await accountsApi.open('private-token', 'same-key');
});

test('funding sends exact money strings and a stable request key', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/development/funding');
    assert.equal(options.method, 'POST');
    assert.equal(
      (options.headers as Record<string, string>)['Idempotency-Key'],
      'same-funding-key',
    );
    assert.deepEqual(JSON.parse(options.body as string), {
      account_id: 'account',
      amount: '10000000',
    });
    return Response.json(
      { id: 'journal', amount: '10000000', balance: '10000000' },
      { status: 201 },
    );
  });
  const result = await ledgerApi.fund('private-token', 'account', '10000000', 'same-funding-key');
  assert.equal(result.balance, '10000000');
});

test('funding rejection is described as a funding error', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ detail: 'private' }, { status: 409 }),
  );
  await assert.rejects(ledgerApi.fund('token', 'account', '1', 'key'), (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.match(error.message, /충전/);
    assert.ok(!error.message.includes('이메일') && !error.message.includes('private'));
    return true;
  });
});

test('MyData requests a specific month and preserves exact money strings', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    assert.equal(url, '/api/v1/my-data?month=2026-11');
    return Response.json({ total_balance: '99999999999999999999' });
  });
  assert.equal((await ledgerApi.summary('token', '2026-11')).total_balance, '99999999999999999999');
});

test('renaming an account PATCHes only its display name', async (t) => {
  const { accountsApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/accounts/account-id');
    assert.equal(options.method, 'PATCH');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    assert.deepEqual(JSON.parse(options.body as string), { display_name: '여행 통장' });
    return Response.json({ id: 'account-id', display_name: '여행 통장' });
  });
  assert.equal(
    (await accountsApi.rename('token', 'account-id', '여행 통장')).display_name,
    '여행 통장',
  );
});

test('invalid nickname errors explain the name requirements', async (t) => {
  const { accountsApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async () => Response.json({}, { status: 422 }));
  await assert.rejects(accountsApi.rename('token', 'account-id', ''), (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.match(error.message, /계좌명/);
    return true;
  });
});

test('transfers send only the chosen source, destination number and precise money with the same key', async (t) => {
  const { transfersApi } = await import('./client.ts');
  const draft = {
    source_id: 'source',
    destination_account_number: '100000000002',
    amount: '9007199254740993',
  };
  const keys: string[] = [];
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/transfers');
    assert.equal(options.method, 'POST');
    assert.equal(options.cache, 'no-store');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    keys.push((options.headers as Record<string, string>)['Idempotency-Key']);
    assert.deepEqual(JSON.parse(options.body as string), draft);
    return Response.json({ operation: 'TRANSFER', amount: draft.amount }, { status: 201 });
  });
  assert.equal((await transfersApi.submit('token', draft, 'same-key')).amount, draft.amount);
  await transfersApi.submit('token', draft, 'same-key');
  assert.deepEqual(keys, ['same-key', 'same-key']);
});

test('transfer recovery is read only and preserves a recorded rejection', async (t) => {
  const { transfersApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/transfers/requests/request-key');
    assert.equal(options.method, 'GET');
    assert.equal(options.body, undefined);
    return Response.json({
      status: 409,
      body: { operation: 'TRANSFER', code: 'INSUFFICIENT_BALANCE' },
    });
  });
  const result = await transfersApi.result('token', 'request-key');
  assert.equal(result.status, 409);
  assert.deepEqual(result.body, { operation: 'TRANSFER', code: 'INSUFFICIENT_BALANCE' });
});

test('history filters and pagination preserve the same criteria without tokens in URLs', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    const parsed = new URL(url, 'http://localhost');
    assert.equal(parsed.pathname, '/api/v1/transactions');
    assert.equal(parsed.searchParams.get('min_amount'), '9007199254740993');
    assert.equal(parsed.searchParams.get('q'), '가상 카페 & 식당');
    assert.equal(parsed.searchParams.get('direction'), 'out');
    assert.equal(parsed.searchParams.get('date_from'), '2026-11-01');
    assert.equal(parsed.searchParams.get('cursor'), 'opaque-cursor');
    assert.ok(!url.includes('private-token'));
    assert.equal(options.method, 'GET');
    return Response.json({ items: [], next_cursor: null });
  });
  await ledgerApi.history(
    'private-token',
    {
      min_amount: '9007199254740993',
      q: '가상 카페 & 식당',
      direction: 'out',
      date_from: '2026-11-01',
    },
    'opaque-cursor',
  );
});

test('spending analysis uses the selected month and does not mutate accounts', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/my-data/analysis?month=2026-11');
    assert.equal(options.method, 'GET');
    assert.equal(options.body, undefined);
    return Response.json({ month: '2026-11', total: '99999999999999999999' });
  });
  assert.equal((await ledgerApi.analysis('token', '2026-11')).total, '99999999999999999999');
});

test('sample spending is created for the authenticated user without an owner override', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/development/demo-data');
    assert.equal(options.method, 'POST');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    assert.equal((options.headers as Record<string, string>)['X-Flow-Request'], '1');
    assert.deepEqual(JSON.parse(options.body as string), {});
    return Response.json(
      { created: 320, replayed: 0, accounts: 3, expense_count: 300, months: ['2026-11'] },
      { status: 201 },
    );
  });
  assert.equal((await ledgerApi.seedSpending('token')).accounts, 3);
});

test('personal chat sends authenticated questions and scoped context only in the POST body', async (t) => {
  const { chatbotApi } = await import('./client.ts');
  const context = {
    topic: 'expense' as const,
    month: '2026-11',
    category: '카페',
    merchant: null,
    day: null,
    direction: 'all' as const,
    minimum: null,
    maximum: null,
    limit: 10,
    account_id: 'synthetic-account',
  };
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/chatbot/messages');
    assert.equal(options.method, 'POST');
    assert.equal(options.cache, 'no-store');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer private-token');
    assert.deepEqual(JSON.parse(options.body as string), {
      question: '그럼 이번 달은?',
      context,
      account_id: 'synthetic-account',
    });
    return Response.json({ kind: 'data', paragraphs: ['실제 조회 결과'], context });
  });
  const reply = await chatbotApi.ask(
    'private-token',
    '그럼 이번 달은?',
    context,
    'synthetic-account',
  );
  assert.equal(reply.kind, 'data');
  assert.deepEqual(reply.context, context);
});

test('personal chat failures do not turn into fabricated data or expose database details', async (t) => {
  const { chatbotApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ detail: 'secret SQL connection details' }, { status: 503 }),
  );
  await assert.rejects(chatbotApi.ask('token', '내 잔액'), (error: unknown) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 503);
    assert.ok(!error.message.includes('secret'));
    return true;
  });
});

test('persisted chat retries preserve request and conversation IDs without client-owned context', async (t) => {
  const { conversationApi } = await import('./client.ts');
  const payload = {
    conversation_id: 'conversation',
    request_id: 'same-request',
    question: '내 잔액',
  };
  let calls = 0;
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    calls++;
    assert.equal(url, '/api/v1/chatbot/conversations/messages');
    assert.equal(options.method, 'POST');
    assert.equal(options.cache, 'no-store');
    assert.deepEqual(JSON.parse(options.body as string), payload);
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    return Response.json({ kind: 'data', paragraphs: ['저장된 답변'] });
  });
  await conversationApi.send('token', payload);
  await conversationApi.send('token', payload);
  assert.equal(calls, 2);
});

test('closing a conversation and loading summaries use authenticated owner-scoped endpoints', async (t) => {
  const { conversationApi } = await import('./client.ts');
  const requests: string[] = [];
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    requests.push(url);
    assert.equal(options.cache, 'no-store');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    if (url.endsWith('/end')) {
      assert.equal(options.method, 'POST');
      assert.deepEqual(JSON.parse(options.body as string), { conversation_id: 'conversation' });
      return Response.json({ summary_pending: true });
    }
    assert.equal(options.method, 'GET');
    return Response.json({ items: [], next_cursor: null });
  });
  await conversationApi.end('token', 'conversation');
  await conversationApi.summaries('token', {
    before: '2026-11-01T00:00:00+09:00',
    before_id: 'cursor-id',
  });
  assert.match(requests[1], /before_id=cursor-id/);
  assert.ok(!requests[1].includes('token'));
});

test('MyData report follows the selected month without a user-specified length', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/my-data/report?month=2026-12');
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    return Response.json({ month: '2026-12', paragraphs: [] });
  });
  await ledgerApi.report('token', '2026-12');
});

test('empty current-month demo request sends a server-checked condition with no owner override', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/development/demo-data');
    assert.equal(options.method, 'POST');
    assert.deepEqual(JSON.parse(options.body as string), { current_month_if_empty: true });
    return Response.json({ created: 0 });
  });
  await ledgerApi.seedSpending('token', true);
});

test('manual report refresh is authenticated and returns pending generation metadata', async (t) => {
  const { ledgerApi } = await import('./client.ts');
  t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/v1/my-data/report/refresh?month=2026-12');
    assert.equal(options.method, 'POST');
    assert.deepEqual(JSON.parse(options.body as string), {});
    assert.equal((options.headers as Record<string, string>).Authorization, 'Bearer token');
    return Response.json(
      { status: 'pending', month: '2026-12', retry_after: 2, previous_report_id: 'old' },
      { status: 202 },
    );
  });
  const result = await ledgerApi.refreshReport('token', '2026-12');
  assert.equal(result.status, 'pending');
});
