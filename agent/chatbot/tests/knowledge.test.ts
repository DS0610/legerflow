import assert from 'node:assert/strict';
import { test } from 'node:test';
import { answerQuestion } from '../services/answer.ts';
import { helpArticles } from '../knowledge/faqs.ts';
import { searchHelp } from '../services/search.ts';

test('FAQ search normalizes Korean spacing and filters categories', () => {
  assert.ok(searchHelp('계좌명 변경').some((article) => article.id === 'account-name'));
  assert.ok(searchHelp('시간 연장', '로그인').some((article) => article.id === 'session-expiry'));
  assert.equal(searchHelp('계좌명 변경', '로그인').length, 0);
  assert.equal(searchHelp('').length, helpArticles.length);
  assert.equal(searchHelp('모르는 서비스 질문').length, 0);
});

test('each suggested and exact FAQ question returns its own published answer', () => {
  for (const article of helpArticles) {
    const reply = answerQuestion(article.question);
    assert.equal(reply.articleId, article.id, article.question);
    assert.deepEqual(reply.paragraphs, article.paragraphs);
    assert.deepEqual(reply.link, article.link);
  }
});

for (const [question, id] of [
  ['통장 닉네임을 바꾸고 싶어요', 'account-name'],
  ['이체가 실패했는데 응답도 없고 잔액 부족인지 모르겠어요', 'transfer-pending'],
  ['이체 결과 확인은 어디서 해요?', 'transfer-pending'],
  ['이체할 때 잔액 부족이라고 떠요', 'transfer-rejected'],
  ['다른 사람에게 이체할 수 있어?', 'transfer-start'],
  ['로그인 시간 연장하는 법', 'session-expiry'],
  ['비번을 잊어버렸어요', 'login-trouble'],
  ['소비 분석을 보고 싶어요', 'mydata-month'],
  ['가상 자금 충전은 어떻게 하나요?', 'funding'],
  ['충전 결과 확인을 누르라는데 어떻게 해요?', 'funding'],
  ['계좌 개설 응답이 없어요. 재시도해도 돼요?', 'account-open'],
  ['가상 자금은 진짜 돈인가요?', 'demo-data'],
  ['이체를 취소하고 싶어요', 'transfer-cancel'],
] as const) {
  test(`chatbot routes the question to ${id}: ${question}`, () => {
    assert.equal(answerQuestion(question).articleId, id);
  });
}

test('unknown questions do not invent answers or external links', () => {
  const reply = answerQuestion('내일 어떤 주식을 살까?');
  assert.equal(reply.articleId, undefined);
  assert.equal(reply.link.to, '/help');
  assert.match(reply.paragraphs[0], /찾지 못/);
});

test('FAQ fallback directs personal queries to the authenticated helper without executing transactions', () => {
  for (const question of ['내 잔액 얼마야?', '이체해줘', '충전해줘', '내 계좌번호 알려줘']) {
    const reply = answerQuestion(question);
    assert.equal(reply.articleId, undefined);
    assert.match(reply.paragraphs[0], /본인의 잔액·계좌·소비 정보/);
    assert.equal(reply.link.to, '/accounts');
  }
});

test('all FAQ ids and links are unique and route to available app screens', () => {
  assert.equal(new Set(helpArticles.map((article) => article.id)).size, helpArticles.length);
  const routes = ['/accounts', '/accounts/new', '/transfers/new', '/profile', '/my-data', '/help'];
  assert.ok(helpArticles.every((article) => routes.includes(article.link.to)));
});
