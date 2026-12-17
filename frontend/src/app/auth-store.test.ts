import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ApiError } from '../api/client.ts';
import type { AuthApi, User } from '../api/client.ts';
import { AuthStore } from './auth-store.ts';

const user: User = {
  id: 'synthetic-id',
  email: 'demo@example.com',
  role: 'CUSTOMER',
  status: 'ACTIVE',
  created_at: '2026-12-02T00:00:00Z',
};
function makeApi(): AuthApi {
  return {
    register: async () => user,
    login: async () => ({
      access_token: 'synthetic-private-token',
      token_type: 'bearer',
      expires_in: 900,
      idle_timeout_seconds: 300,
      idle_expires_at: new Date(Date.now() + 300_000).toISOString(),
      session_expires_at: new Date(Date.now() + 7_200_000).toISOString(),
    }),
    me: async () => user,
    refresh: async () => ({
      access_token: 'synthetic-private-token',
      token_type: 'bearer',
      expires_in: 900,
      idle_timeout_seconds: 300,
      idle_expires_at: new Date(Date.now() + 300_000).toISOString(),
      session_expires_at: new Date(Date.now() + 7_200_000).toISOString(),
    }),
    logout: async () => {},
  };
}

test('login loads the user and keeps the token out of exposed state', async (t) => {
  const store = new AuthStore(makeApi());
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  assert.deepEqual(store.getSnapshot().user, user);
  assert.ok(!JSON.stringify(store.getSnapshot()).includes('synthetic-private-token'));
  await store.logout();
  assert.equal(store.getSnapshot().user, null);
  assert.equal(new AuthStore(makeApi()).getSnapshot().user, null);
});

test('an expired session removes user data', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1000 });
  const store = new AuthStore(makeApi());
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  t.mock.timers.tick(300_000);
  assert.equal(store.getSnapshot().user, null);
  assert.ok(store.getSnapshot().notice?.includes('만료'));
});

test('a delayed login cannot restore a logged-out session', async () => {
  const client = makeApi();
  let release: (value: User) => void = () => {};
  client.me = () =>
    new Promise<User>((resolve) => {
      release = resolve;
    });
  const store = new AuthStore(client);
  const pending = store.login('demo@example.com', 'Ab9!xy');
  await Promise.resolve();
  await store.logout();
  release(user);
  await pending;
  assert.equal(store.getSnapshot().user, null);
});

test('a stale refresh cannot restore user data after logout', async (t) => {
  const client = makeApi();
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  let release: (value: User) => void = () => {};
  client.me = () =>
    new Promise<User>((resolve) => {
      release = resolve;
    });
  const pending = store.refresh();
  await Promise.resolve();
  await Promise.resolve();
  await store.logout();
  release(user);
  await pending;
  assert.equal(store.getSnapshot().user, null);
});

test('startup restores login from the HttpOnly session exactly once', async (t) => {
  const client = makeApi();
  let calls = 0;
  const refresh = client.refresh;
  client.refresh = async () => {
    calls++;
    return refresh();
  };
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await Promise.all([store.restore(), store.restore()]);
  assert.equal(calls, 1);
  assert.deepEqual(store.getSnapshot().user, user);
  assert.equal(store.getSnapshot().restoring, false);
});

test('an absent session opens login; a network failure offers retry instead', async () => {
  const client = makeApi();
  client.refresh = async () => {
    throw new ApiError(401, 'No session');
  };
  const store = new AuthStore(client);
  await store.restore();
  assert.equal(store.getSnapshot().user, null);
  assert.equal(store.getSnapshot().restoreError, null);
  client.refresh = async () => {
    throw new ApiError(503, 'Unavailable');
  };
  await store.restore(true);
  assert.ok(store.getSnapshot().restoreError);
});

test('background maintenance does not renew an idle session', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1000 });
  const client = makeApi();
  let calls = 0;
  const refresh = client.refresh;
  client.refresh = async () => {
    calls++;
    return refresh();
  };
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  await store.maintain();
  assert.equal(calls, 0);
  t.mock.timers.tick(1000);
  store.activity();
  await store.maintain();
  assert.equal(calls, 1);
});

test('absolute deadline is enforced even with user activity', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1000 });
  const client = makeApi();
  const login = client.login;
  client.login = async (credentials) => ({
    ...(await login(credentials)),
    session_expires_at: new Date(Date.now() + 2000).toISOString(),
  });
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  t.mock.timers.tick(1000);
  store.activity();
  t.mock.timers.tick(1000);
  assert.equal(store.getSnapshot().user, null);
});

test('failed server logout is not reported as a successful logout', async (t) => {
  const client = makeApi();
  const store = new AuthStore(client);
  t.after(() => {
    client.logout = async () => {};
    return store.logout();
  });
  await store.login('demo@example.com', 'Ab9!xy');
  client.logout = async () => {
    throw new ApiError(503, 'Unavailable');
  };
  await store.logout();
  assert.deepEqual(store.getSnapshot().user, user);
  assert.ok(store.getSnapshot().refreshError);
});

test('failed manual extension reports an error without claiming server success', async (t) => {
  const client = makeApi();
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  client.refresh = async () => {
    throw new ApiError(503, 'Unavailable');
  };
  await store.keepAlive();
  assert.deepEqual(store.getSnapshot().user, user);
  assert.ok(store.getSnapshot().refreshError?.includes('연장하지 못했습니다'));
});

test('cross-tab logout clears local credentials without another server logout', async (t) => {
  const client = makeApi();
  let calls = 0;
  client.logout = async () => {
    calls++;
  };
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  store.acceptRemoteLogout();
  assert.equal(store.getSnapshot().user, null);
  assert.equal(calls, 0);
  assert.equal(store.getSnapshot().broadcastLogout, false);
});

test('temporary server failure preserves known user information with an error', async (t) => {
  const client = makeApi();
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  client.me = async () => {
    throw new ApiError(503, 'Unavailable');
  };
  await store.refresh();
  assert.deepEqual(store.getSnapshot().user, user);
  assert.ok(store.getSnapshot().refreshError);
});

test('unauthorized refresh clears the session', async (t) => {
  const client = makeApi();
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  client.me = async () => {
    throw new ApiError(401, 'Expired');
  };
  await store.refresh();
  assert.equal(store.getSnapshot().user, null);
});

test('business requests refresh expired access tokens once without replaying mutations', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1000 });
  const client = makeApi();
  const login = client.login;
  client.login = async (credentials) => ({ ...(await login(credentials)), expires_in: 60 });
  let refreshes = 0;
  const refresh = client.refresh;
  client.refresh = async () => {
    refreshes++;
    return { ...(await refresh()), access_token: 'renewed-token' };
  };
  const store = new AuthStore(client);
  t.after(() => store.logout());
  await store.login('demo@example.com', 'Ab9!xy');
  t.mock.timers.tick(61_000);
  let operations = 0;
  const run = (token: string) => {
    operations++;
    assert.equal(token, 'renewed-token');
    return Promise.resolve('created');
  };
  assert.deepEqual(await Promise.all([store.authorized(run), store.authorized(run)]), [
    'created',
    'created',
  ]);
  assert.equal(refreshes, 1);
  assert.equal(operations, 2);
  let failedPosts = 0;
  await assert.rejects(
    store.authorized(async () => {
      failedPosts++;
      throw new ApiError(401, 'expired');
    }),
  );
  assert.equal(failedPosts, 1);
  assert.equal(store.getSnapshot().user, null);
});

test('late account data is discarded after logout', async () => {
  const store = new AuthStore(makeApi());
  await store.login('demo@example.com', 'Ab9!xy');
  let release: (value: string) => void = () => {};
  const pending = store.authorized(
    () =>
      new Promise<string>((resolve) => {
        release = resolve;
      }),
  );
  await store.logout();
  release('private-account');
  await assert.rejects(pending);
});
