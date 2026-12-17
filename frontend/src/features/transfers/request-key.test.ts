import assert from 'node:assert/strict';
import { test } from 'node:test';
import { beginTransfer, clearTransfer, finishTransfer, pendingTransferKey } from './request-key.ts';

function storage() {
  const values = new Map<string, string>();
  return {
    values,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value);
    },
    removeItem: (key: string) => {
      values.delete(key);
    },
  };
}

test('pending transfer key survives retries and page restoration without storing account or money data', () => {
  const saved = storage();
  assert.equal(pendingTransferKey(saved, 'owner'), null);
  const key = beginTransfer(saved, 'owner');
  assert.equal(beginTransfer(saved, 'owner', key), key);
  assert.equal(pendingTransferKey(saved, 'owner'), key);
  assert.deepEqual([...saved.values], [['flow-transfer:owner', key]]);
  assert.notEqual(beginTransfer(saved, 'other'), key);
});

test('confirmed terminal result can be cleared before an explicitly new transfer', () => {
  const saved = storage();
  const key = beginTransfer(saved, 'owner');
  clearTransfer(saved, 'owner', key);
  assert.equal(pendingTransferKey(saved, 'owner'), null);
  assert.notEqual(beginTransfer(saved, 'owner'), key);
});

test('a retry never silently creates a new request when the saved key disappeared', () => {
  const saved = storage();
  const key = beginTransfer(saved, 'owner');
  saved.values.clear();
  assert.throws(() => beginTransfer(saved, 'owner', key));
  assert.equal(saved.values.size, 0);
});

test('a different pending request cannot be overwritten or cleared by a stale screen', () => {
  const saved = storage();
  const old = beginTransfer(saved, 'owner');
  clearTransfer(saved, 'owner', old);
  const current = beginTransfer(saved, 'owner');
  assert.throws(() => beginTransfer(saved, 'owner', old));
  assert.throws(() => clearTransfer(saved, 'owner', old));
  assert.equal(pendingTransferKey(saved, 'owner'), current);
});

test('blocked, broken or corrupted storage stops request preparation', () => {
  const saved = storage();
  saved.values.set('flow-transfer:owner', 'not-a-uuid');
  assert.throws(() => beginTransfer(saved, 'owner'));
  const blocked = {
    getItem: () => null,
    setItem: () => {
      throw new Error('blocked');
    },
  };
  assert.throws(() => beginTransfer(blocked, 'owner'));
  assert.throws(() => beginTransfer({ getItem: () => null, setItem: () => {} }, 'owner'));
});

for (const status of [201, 404, 409, 422]) {
  test(`confirmed result ${status} clears the pending key so returning opens a fresh transfer`, () => {
    const saved = storage();
    const key = beginTransfer(saved, 'owner');
    finishTransfer(saved, 'owner', key, { status, body: { operation: 'TRANSFER' } });
    assert.equal(pendingTransferKey(saved, 'owner'), null);
    assert.notEqual(beginTransfer(saved, 'owner'), key);
  });
}

test('unconfirmed or unrelated results preserve the key for safe recovery', () => {
  const saved = storage();
  const key = beginTransfer(saved, 'owner');
  assert.throws(() =>
    finishTransfer(saved, 'owner', key, { status: 503, body: { operation: 'TRANSFER' } }),
  );
  assert.throws(() =>
    finishTransfer(saved, 'owner', key, { status: 201, body: { operation: 'FUNDING' } }),
  );
  assert.equal(pendingTransferKey(saved, 'owner'), key);
});
