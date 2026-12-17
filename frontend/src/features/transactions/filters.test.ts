import assert from 'node:assert/strict';
import { test } from 'node:test';
import { defaultFilters, filterError } from './filters.ts';

test('monthly defaults respect leap years and year boundaries', () => {
  assert.deepEqual(defaultFilters('2024-02'), {
    direction: 'all',
    date_from: '2024-02-01',
    date_to: '2024-02-29',
  });
  assert.equal(defaultFilters('2026-12').date_to, '2026-12-31');
  assert.deepEqual(defaultFilters(), { direction: 'all' });
});

test('money filters preserve precision beyond the JavaScript safe integer limit', () => {
  assert.equal(filterError({ min_amount: '9007199254740993', max_amount: '9007199254740994' }), '');
  assert.notEqual(
    filterError({ min_amount: '9007199254740994', max_amount: '9007199254740993' }),
    '',
  );
  assert.equal(filterError({ min_amount: '0', max_amount: '0' }), '');
});

test('invalid date and money ranges are rejected before querying', () => {
  assert.notEqual(filterError({ date_from: '2026-12-01', date_to: '2026-11-01' }), '');
  for (const amount of ['-1', '1.1', '01', '1e3', 'NaN', '9'.repeat(21)])
    assert.notEqual(filterError({ min_amount: amount }), '');
});
