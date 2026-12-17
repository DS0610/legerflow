import { useEffect, useRef, useState } from 'react';
import { conversationApi } from '../../api/client.ts';
import type { ChatSummary, ChatSummaryHeading } from '../../api/client.ts';
import { useAuth } from '../../app/AuthProvider.tsx';

const timestamp = (value: string) =>
  new Date(value).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', hour12: false });

export function ConversationHistory({
  onResume,
  disabled,
}: {
  onResume: (summary: ChatSummary) => void;
  disabled: boolean;
}) {
  const { store } = useAuth();
  const [items, setItems] = useState<ChatSummaryHeading[]>([]);
  const [selected, setSelected] = useState<ChatSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [listError, setListError] = useState('');
  const [retry, setRetry] = useState(0);
  const generation = useRef(0);

  useEffect(() => {
    let cancelled = false;
    let fetching = false;
    async function refresh() {
      if (fetching) return;
      fetching = true;
      try {
        const page = await store.authorized(conversationApi.summaries);
        if (!cancelled) {
          setItems(page.items);
          setListError('');
        }
      } catch (err) {
        if (!cancelled)
          setListError(err instanceof Error ? err.message : '이전 대화를 불러오지 못했습니다.');
      } finally {
        fetching = false;
      }
    }
    void refresh();
    // A closed conversation appears automatically once the background archive commits.
    const timer = window.setInterval(() => void refresh(), 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [store, retry]);
  useEffect(
    () => () => {
      generation.current++;
    },
    [],
  );

  async function openSummary(id: string) {
    const current = ++generation.current;
    setLoading(true);
    setError('');
    try {
      const summary = await store.authorized((token) => conversationApi.detail(token, id));
      if (generation.current === current) setSelected(summary);
    } catch (err) {
      if (generation.current === current)
        setError(err instanceof Error ? err.message : '대화 기록을 불러오지 못했습니다.');
    } finally {
      if (generation.current === current) setLoading(false);
    }
  }

  return (
    <div className="help-chat-history" aria-busy={loading}>
      {selected ? (
        <>
          <button type="button" onClick={() => setSelected(null)}>
            목록으로
          </button>
          <h3>{selected.title}</h3>
          <p className="help-chat-history-note">
            작성 <time dateTime={selected.saved_at}>{timestamp(selected.saved_at)}</time>
          </p>
          <h4>대화 요약</h4>
          <p>{selected.summary}</p>
          <h4>질문과 답변</h4>
          {selected.exchanges.length ? (
            selected.exchanges.map((turn) => (
              <article key={turn.request_id}>
                <strong>나</strong>
                <p>{turn.question}</p>
                <strong>FLOW</strong>
                {turn.reply.paragraphs.map((paragraph, index) => (
                  <p key={index}>{paragraph}</p>
                ))}
                <small>{timestamp(turn.occurred_at)} · 당시 조회한 기록</small>
              </article>
            ))
          ) : (
            <p>이전 방식으로 저장된 대화라 요약만 남아 있습니다.</p>
          )}
          <button type="button" disabled={disabled} onClick={() => onResume(selected)}>
            이 맥락으로 새 대화
          </button>
        </>
      ) : (
        <>
          <p className="help-chat-history-note">
            최근 종료된 대화 10개를 보관합니다. 제목을 누르면 요약과 대화 기록을 확인할 수 있어요.
          </p>
          <button type="button" onClick={() => setRetry((value) => value + 1)}>
            목록 새로고침
          </button>
          {listError && <p role="alert">{listError}</p>}
          {!items.length && !listError && (
            <p>아직 저장된 기록이 없습니다. 종료한 대화는 요약 후 자동으로 표시됩니다.</p>
          )}
          {items.map((item) => (
            <button
              className="help-chat-history-entry"
              type="button"
              key={item.id}
              disabled={loading}
              onClick={() => void openSummary(item.id)}
            >
              <strong>{item.title}</strong>
              <time dateTime={item.saved_at}>{timestamp(item.saved_at)}</time>
            </button>
          ))}
        </>
      )}
      {loading && <p role="status">대화 기록을 불러오고 있어요.</p>}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
