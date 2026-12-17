import articles from './articles.json' with { type: 'json' };
import type { HelpArticle } from '../types/index.ts';

export const helpCategories = [
  '전체',
  '계좌',
  '이체',
  '로그인',
  '마이데이터',
  '가상 자금',
] as const;
export const helpArticles = articles as HelpArticle[];
