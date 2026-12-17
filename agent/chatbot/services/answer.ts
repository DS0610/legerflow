import { helpArticles } from '../knowledge/faqs.ts';
import type { HelpReply } from '../types/index.ts';
import { normalize } from '../utils/normalize.ts';

export function answerQuestion(question: string): HelpReply {
  const query = normalize(question);
  if (
    [
      '내잔액얼마',
      '내잔액알려',
      '잔액얼마',
      '잔액알려',
      '이체해줘',
      '송금해줘',
      '충전해줘',
      '내계좌번호알려',
    ].some((phrase) => query.includes(phrase))
  ) {
    return {
      paragraphs: [
        '로그인한 본인의 잔액·계좌·소비 정보는 금융 도우미에서 조회할 수 있습니다. 이체·충전은 챗봇에서 실행하지 않으므로 해당 화면에서 직접 진행해 주세요.',
      ],
      link: { to: '/accounts', label: '내 계좌 확인' },
    };
  }
  if (
    ['안녕', '안녕하세요', '안녕하세요반가워요', '하이', 'hello', '도움', '도와줘'].includes(query)
  ) {
    return {
      paragraphs: [
        '안녕하세요! FLOW 금융 도우미예요. “지난달 소비”, “내 잔액”, “주요 소비처”를 물어보세요. 계좌명 변경이나 이체 결과 확인 같은 이용 방법도 안내합니다.',
      ],
      link: { to: '/help', label: '전체 이용안내 보기' },
    };
  }
  const ranked = helpArticles
    .map((article) => {
      const matches = article.keywords.map(normalize).filter((keyword) => query.includes(keyword));
      const score =
        normalize(article.question) === query
          ? 1000
          : Math.max(0, ...matches.map((keyword) => keyword.length)) +
            (matches.length ? Math.min(matches.length, 3) * 0.1 : 0);
      const funding = query.includes('충전');
      const opening = ['계좌개설', '통장개설', '계좌만들', '통장만들'].some((phrase) =>
        query.includes(phrase),
      );
      const pending =
        !funding &&
        !opening &&
        [
          '응답',
          '결과확인',
          '결과를확인하지',
          '결과가안',
          '재시도',
          '중복',
          '다시보내',
          '확인중',
        ].some((phrase) => query.includes(phrase));
      const realMoney = [
        '실제돈',
        '진짜돈',
        '실제인가',
        '진짜인가',
        '실제은행',
        '더미',
        '가짜',
      ].some((phrase) => query.includes(phrase));
      return {
        article,
        score:
          score +
          (article.id === 'transfer-pending' && pending ? 20 : 0) +
          (article.id === 'funding' && funding ? 10 : 0) +
          (article.id === 'account-open' && opening ? 10 : 0) +
          (article.id === 'demo-data' && realMoney ? 20 : 0),
      };
    })
    .sort((a, b) => b.score - a.score);
  if (!query || ranked[0].score === 0) {
    return {
      paragraphs: [
        '질문에 맞는 안내를 찾지 못했어요. “지난달 소비”, “내 잔액”, “11월 카테고리별 소비”, “계좌명 변경”처럼 기간과 조회 항목 또는 기능을 알려주세요.',
      ],
      link: { to: '/help', label: '전체 이용안내에서 찾아보기' },
    };
  }
  const article = ranked[0].article;
  return { paragraphs: article.paragraphs, articleId: article.id, link: article.link };
}
