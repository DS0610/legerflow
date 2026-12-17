import assert from 'node:assert/strict';
import { test } from 'node:test';
import { seoulMonth } from './period.ts';

test('current MyData month follows Seoul time across the year boundary', () => {
  assert.equal(seoulMonth(new Date('2026-12-31T14:59:59Z')), '2026-12');
  assert.equal(seoulMonth(new Date('2026-12-31T15:00:00Z')), '2027-01');
});
