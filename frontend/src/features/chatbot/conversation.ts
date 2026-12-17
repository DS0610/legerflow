import type { ChatMessage } from './types.ts';

export const welcome: ChatMessage = {
  id: 0,
  role: 'assistant',
  paragraphs: [
    '안녕하세요! 내 계좌와 마이데이터를 바탕으로 답해드려요. “지난달 카페에 얼마 썼어?”, “내 잔액 알려줘”처럼 질문해 보세요. 기간을 말하지 않으면 앞선 조회 월 또는 직전 완료 월을 사용합니다.',
  ],
};
export const suggested = [
  { id: 'spending', label: '지난달 소비', question: '지난달 소비를 요약해줘' },
  { id: 'balance', label: '내 잔액', question: '내 잔액은 얼마야?' },
  { id: 'merchants', label: '주요 소비처', question: '지난달 어디에 가장 많이 썼어?' },
];
