import type { helpCategories } from '../knowledge/faqs.ts';

export type HelpCategory = Exclude<(typeof helpCategories)[number], '전체'>;
export interface HelpArticle {
  id: string;
  category: HelpCategory;
  question: string;
  paragraphs: string[];
  keywords: string[];
  link: { to: string; label: string };
}

export interface HelpReply {
  paragraphs: string[];
  articleId?: string;
  link: { to: string; label: string };
}
