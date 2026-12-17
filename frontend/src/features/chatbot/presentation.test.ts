import assert from 'node:assert/strict';
import { test } from 'node:test';
import { replyMessage, restoredMessages } from './presentation.ts';
import type { PersonalChatReply } from '../../api/client.ts';

const reply: PersonalChatReply = {
  kind: 'data',
  paragraphs: ['실제로 저장된 답변'],
  source: '본인 데이터',
  as_of: '2026-12-03T12:00:00+09:00',
  link: { to: '/my-data', label: '확인' },
  context: {
    topic: 'expense',
    month: '2026-11',
    category: '카페',
    merchant: null,
    day: 3,
    direction: 'all',
    minimum: null,
    maximum: null,
    limit: 10,
    account_id: null,
  },
};
test('restoration displays the original stored answer, source and query time without re-querying', () => {
  const messages = restoredMessages({
    id: 'conversation',
    resumed_from: null,
    context: reply.context,
    created_at: reply.as_of,
    updated_at: reply.as_of,
    exchanges: [{ request_id: 'request', question: '원래 질문', reply, occurred_at: reply.as_of }],
  });
  assert.equal(messages.length, 3);
  assert.deepEqual(messages[1].paragraphs, ['원래 질문']);
  assert.deepEqual(messages[2].paragraphs, reply.paragraphs);
  assert.equal(messages[2].scope, '2026-11-03');
  assert.equal(messages[2].asOf, reply.as_of);
});
test('current balance is explicitly separated from historical query months', () => {
  assert.equal(
    replyMessage({ ...reply, context: { ...reply.context!, topic: 'balance' } }, 1).scope,
    '현재 정보',
  );
  assert.equal(restoredMessages(null).length, 1);
});
