import { helpArticles, helpCategories } from '../knowledge/faqs.ts';
import type { HelpArticle } from '../types/index.ts';
import { normalize } from '../utils/normalize.ts';

export function searchHelp(
  query: string,
  category: (typeof helpCategories)[number] = '전체',
): HelpArticle[] {
  const needle = normalize(query);
  return helpArticles.filter(
    (article) =>
      (category === '전체' || article.category === category) &&
      (!needle ||
        [article.question, ...article.paragraphs, ...article.keywords].some((text) =>
          normalize(text).includes(needle),
        )),
  );
}
