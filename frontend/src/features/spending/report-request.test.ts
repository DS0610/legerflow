import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { MyDataNarrative, PendingReport } from '../../api/client.ts';
import { waitForReport } from './report-request.ts';

const report = (id: string): MyDataNarrative => ({
  id,
  cache_status: 'cached',
  generated_at: '2026-12-04T00:00:00Z',
  checked_at: null,
  month: '2026-12',
  previous_month: '2026-11',
  comparison_basis: 'same_days',
  comparison_days: 4,
  paragraphs: [],
  line_count: 0,
  status: 'generated',
  model: 'qwen3:4b',
  as_of: '2026-12-04T00:00:00Z',
  source: '합성 데이터',
  category_comparisons: [],
  change_drivers: {
    available: false,
    direction: 'unavailable',
    gross_increase: '0',
    gross_decrease: '0',
    primary_driver: null,
    increases: [],
    decreases: [],
  },
  saving_scenarios: [],
  savings_observed_days: 4,
});
const pending: PendingReport = {
  status: 'pending',
  month: '2026-12',
  retry_after: 2,
  previous_report_id: 'old',
};

test('a cached report is displayed without polling or waiting', async () => {
  const saved = report('saved');
  const fail = async (): Promise<never> => {
    throw new Error('Unexpected request');
  };
  assert.equal(await waitForReport(Promise.resolve(saved), fail, () => true, fail), saved);
});

test('refresh polling waits for a new version even if a normal GET still returns the old cached report', async () => {
  const responses = [report('old'), { ...pending, previous_report_id: null }, report('new')];
  let reads = 0;
  const result = await waitForReport(
    Promise.resolve(pending),
    async () => responses[reads++],
    () => true,
    async () => {},
  );
  assert.equal(result?.id, 'new');
  assert.equal(reads, 3);
});

test('changing the month or leaving the page stops polling without delivering a stale report', async () => {
  let active = true;
  let reads = 0;
  const result = await waitForReport(
    Promise.resolve(pending),
    async () => {
      reads++;
      return report('new');
    },
    () => active,
    async () => {
      active = false;
    },
  );
  assert.equal(result, null);
  assert.equal(reads, 0);
});
