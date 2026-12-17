import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { AppShell } from '../components/AppShell.tsx';
import { Icon } from '../components/Icon.tsx';
import { helpArticles, helpCategories, searchHelp } from '@agent/chatbot';

export function HelpPage() {
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<(typeof helpCategories)[number]>('전체');
  const [expanded, setExpanded] = useState<string | null>(null);
  useEffect(() => {
    document.title = '이용안내 · FLOW';
  }, []);
  const articles = searchHelp(query, category);
  return (
    <AppShell title="이용안내">
      <div className="page-heading">
        <div>
          <span className="eyebrow">HOW CAN WE HELP?</span>
          <h1>무엇이 궁금하세요?</h1>
          <p>자주 묻는 질문에서 FLOW 이용 방법을 찾아보세요.</p>
        </div>
      </div>
      <section className="panel help-search-panel">
        <label htmlFor="help-search">궁금한 내용 검색</label>
        <div className="help-search">
          <Icon name="help" />
          <input
            id="help-search"
            type="search"
            value={query}
            maxLength={200}
            placeholder="예: 계좌명 변경, 이체 결과 확인"
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        <div className="help-categories" role="group" aria-label="질문 분류">
          {helpCategories.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={category === item}
              onClick={() => setCategory(item)}
            >
              {item}
            </button>
          ))}
        </div>
      </section>
      <section className="panel help-questions" aria-labelledby="faq-heading">
        <div className="panel-heading">
          <h2 id="faq-heading">자주 묻는 질문</h2>
          <span className="subtle-label" role="status">
            {articles.length}개 질문
          </span>
        </div>
        {articles.map((article) => (
          <details className="help-question" key={article.id} open={expanded === article.id}>
            <summary
              onClick={(event) => {
                event.preventDefault();
                setExpanded(expanded === article.id ? null : article.id);
              }}
            >
              <span className="help-question-category">{article.category}</span>
              <span>{article.question}</span>
              <span className="help-expand" aria-hidden="true">
                {expanded === article.id ? '−' : '+'}
              </span>
            </summary>
            <div className="help-answer">
              {article.paragraphs.map((paragraph) => (
                <p key={paragraph}>{paragraph}</p>
              ))}
              <Link to={article.link.to}>{article.link.label} →</Link>
            </div>
          </details>
        ))}
        {!articles.length && (
          <div className="help-empty">
            <Icon name="help" size={36} />
            <h3>검색 결과가 없어요</h3>
            <p>다른 검색어를 입력하거나 전체 분류에서 찾아보세요.</p>
            <button
              className="button button-secondary"
              onClick={() => {
                setQuery('');
                setCategory('전체');
              }}
            >
              전체 질문 보기
            </button>
          </div>
        )}
      </section>
      <p className="help-footnote">
        화면 우측 하단의 챗봇에서도 {helpArticles.length}개의 이용안내를 질문할 수 있어요.
      </p>
    </AppShell>
  );
}
