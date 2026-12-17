import assert from 'node:assert/strict';
import { test } from 'node:test';
import { openingKey, clearOpeningKey, formatWon } from './opening-key.ts';

test('pending opening key survives retries and is scoped to the user', () => {
  const records = new Map<string, string>();
  const storage = {
    getItem: (key: string) => records.get(key) ?? null,
    setItem: (key: string, value: string) => {
      records.set(key, value);
    },
    removeItem: (key: string) => {
      records.delete(key);
    },
  };
  const first = openingKey(storage, 'user-a');
  assert.equal(openingKey(storage, 'user-a'), first);
  assert.notEqual(openingKey(storage, 'user-b'), first);
  clearOpeningKey(storage, 'user-a', 'stale-key');
  assert.equal(openingKey(storage, 'user-a'), first);
  clearOpeningKey(storage, 'user-a', first);
  assert.notEqual(openingKey(storage, 'user-a'), first);
});

test('money formatting preserves amounts above the JavaScript safe integer limit', () => {
  assert.equal(formatWon('99999999999999999999'), '99,999,999,999,999,999,999원');
  assert.equal(formatWon('0'), '0원');
});

test('storage failure stops preparation before any opening can be sent', () => {
  assert.throws(
    () =>
      openingKey(
        {
          getItem: () => null,
          setItem: () => {
            throw new Error('blocked');
          },
        },
        'user-a',
      ),
    /blocked/,
  );
});
