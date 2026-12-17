import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { useAuth } from '../../app/AuthProvider.tsx';
import { ApiError, conversationApi } from '../../api/client.ts';
import type { ChatSummary, StoredChatRequest } from '../../api/client.ts';
import { Icon } from '../../components/Icon.tsx';
import type { ChatMessage } from './types.ts';
import { welcome, suggested } from './conversation.ts';
import { replyMessage, restoredMessages } from './presentation.ts';
import { ConversationHistory } from './ConversationHistory.tsx';
import './chatbot.css';

export function HelpChatbot() {
  const { store } = useAuth();
  const location = useLocation();
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [history, setHistory] = useState(false);
  const [status, setStatus] = useState('');
  const conversationId = useRef<string | null>(null);
  const resumeId = useRef<string | null>(null);
  const resumeDraft = useRef<ChatSummary | null>(null);
  const pending = useRef<StoredChatRequest | null>(null);
  const epoch = useRef(0);
  const alive = useRef(true);
  const processing = useRef(false);
  const endOnIdle = useRef(false);
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([welcome]);
  const nextId = useRef(1);
  const launcher = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const valid = (generation: number) => alive.current && epoch.current === generation;

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      epoch.current++;
    };
  }, []);
  function close() {
    endOnIdle.current = true;
    setOpen(false);
    launcher.current?.focus();
  }
  async function restore() {
    if (processing.current) return;
    processing.current = true;
    setBusy(true);
    const generation = ++epoch.current;
    try {
      const { conversation } = await store.authorized(conversationApi.current);
      if (!valid(generation)) return;
      const keepDraft = !conversation && !conversationId.current && !!resumeDraft.current;
      conversationId.current = conversation?.id ?? null;
      if (!keepDraft) {
        resumeId.current = conversation?.resumed_from ?? null;
        resumeDraft.current = null;
        setMessages(restoredMessages(conversation));
        nextId.current = (conversation?.exchanges.length ?? 0) * 2 + 1;
      }
      pending.current = null;
      setReady(true);
      setStatus('');
    } catch (error) {
      if (valid(generation)) {
        setReady(false);
        setStatus(error instanceof Error ? error.message : '대화를 불러오지 못했습니다.');
      }
    } finally {
      if (valid(generation)) {
        processing.current = false;
        setBusy(false);
      }
    }
  }
  useEffect(() => {
    if (!open) return;
    void restore();
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close();
    };
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
    // Reopening restores any conversation that was not successfully ended.
  }, [open]);
  useEffect(() => {
    if (open && !busy && !history) input.current?.focus();
  }, [open, busy, history]);
  useEffect(() => {
    if (open && thread.current) thread.current.scrollTop = thread.current.scrollHeight;
  }, [open, messages]);

  async function ask(value: string, retry = false) {
    const text = value.trim().slice(0, 400);
    if (!text || processing.current || !ready) return;
    if (pending.current && !retry) {
      setStatus('직전 질문을 다시 보내거나 대화를 다시 불러와 저장 결과를 확인해 주세요.');
      return;
    }
    const selected = location.pathname.match(/^\/accounts\/([0-9a-f-]{36})$/i)?.[1];
    const request = retry
      ? pending.current
      : {
          conversation_id: conversationId.current ?? crypto.randomUUID(),
          request_id: crypto.randomUUID(),
          question: text,
          ...(selected ? { account_id: selected } : {}),
          ...(resumeId.current ? { resume_id: resumeId.current } : {}),
        };
    if (!request) return;
    pending.current = request;
    conversationId.current = request.conversation_id;
    processing.current = true;
    setBusy(true);
    setStatus('');
    const generation = epoch.current;
    if (!retry)
      setMessages((previous) => [
        ...previous,
        { id: nextId.current++, role: 'user', paragraphs: [text] },
      ]);
    setQuestion('');
    try {
      const reply = await store.authorized((token) => conversationApi.send(token, request));
      if (!valid(generation)) return;
      pending.current = null;
      setMessages((previous) => [
        ...previous.filter((message) => !message.retryQuestion),
        replyMessage(reply, nextId.current++),
      ]);
    } catch (error) {
      if (!valid(generation)) return;
      setMessages((previous) => [
        ...previous.filter((message) => !message.retryQuestion),
        {
          id: nextId.current++,
          role: 'assistant',
          paragraphs: [error instanceof Error ? error.message : '답변을 받지 못했습니다.'],
          retryQuestion: text,
        },
      ]);
      setStatus('재시도는 같은 요청으로 저장 결과를 확인합니다.');
    } finally {
      if (valid(generation)) {
        processing.current = false;
        setBusy(false);
      }
    }
  }

  async function newConversation(summary?: ChatSummary, showHistory = false) {
    if (processing.current || !ready) return;
    if (pending.current) {
      setStatus('직전 질문의 저장 결과를 대화 불러오기나 재시도로 확인한 뒤 종료해 주세요.');
      return;
    }
    processing.current = true;
    setBusy(true);
    const generation = ++epoch.current;
    try {
      if (conversationId.current) {
        try {
          await store.authorized((token) => conversationApi.end(token, conversationId.current!));
        } catch (error) {
          if (!(error instanceof ApiError && error.status === 404)) throw error;
        }
      }
      if (!valid(generation)) return;
      conversationId.current = null;
      resumeId.current = summary?.id ?? null;
      resumeDraft.current = summary ?? null;
      pending.current = null;
      setMessages(
        summary
          ? [
              welcome,
              {
                id: nextId.current++,
                role: 'assistant',
                paragraphs: [
                  `이전 대화 요약: ${summary.title}`,
                  summary.summary,
                  '이 맥락으로 새 대화를 시작합니다. 금액은 질문할 때 다시 조회합니다.',
                ],
                source: '저장된 대화 요약',
                asOf: summary.ended_at,
              },
            ]
          : [welcome],
      );
      setQuestion('');
      setHistory(showHistory);
      setStatus(
        summary
          ? '이전 조회 조건을 이어받았습니다.'
          : '대화를 종료했습니다. 요약이 완료되면 이전 대화 목록에 자동으로 표시됩니다.',
      );
    } catch (error) {
      if (valid(generation))
        setStatus(error instanceof Error ? error.message : '새 대화를 시작하지 못했습니다.');
    } finally {
      if (valid(generation)) {
        processing.current = false;
        setBusy(false);
      }
    }
  }
  useEffect(() => {
    if (!open && endOnIdle.current && ready && !busy && !processing.current) {
      endOnIdle.current = false;
      void newConversation();
    }
  }, [open, ready, busy]);

  return (
    <div className="help-chat-widget">
      {open && (
        <section
          id="help-chat-dialog"
          className="help-chat-dialog"
          role="dialog"
          aria-modal="false"
          aria-labelledby="help-chat-title"
          aria-describedby="help-chat-description"
        >
          <header className="help-chat-header">
            <span className="help-chat-avatar">
              <Icon name="robot" size={23} />
            </span>
            <div>
              <h2 id="help-chat-title">FLOW 금융 도우미</h2>
              <p id="help-chat-description">내 데이터 조회 · 이용안내</p>
            </div>
            <button
              className="help-chat-tool"
              type="button"
              aria-label="대화창 닫기"
              onClick={close}
            >
              <Icon name="close" size={20} />
            </button>
          </header>
          <nav className="help-chat-navigation" aria-label="대화 관리">
            <button type="button" disabled={busy || !ready} onClick={() => void newConversation()}>
              새 대화
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setHistory(!history);
                setStatus('');
              }}
            >
              {history ? '대화로 돌아가기' : '이전 대화'}
            </button>
            {!history && (
              <button type="button" disabled={busy} onClick={() => void restore()}>
                대화 불러오기
              </button>
            )}
            <button
              type="button"
              disabled={busy || !ready || !conversationId.current}
              onClick={() => void newConversation(undefined, true)}
            >
              대화 종료
            </button>
          </nav>
          {status && (
            <p className="help-chat-status" role="status">
              {status}
            </p>
          )}
          {history ? (
            <ConversationHistory
              disabled={busy || !ready}
              onResume={(summary) => void newConversation(summary)}
            />
          ) : (
            <>
              <div
                className="help-chat-thread"
                ref={thread}
                role="log"
                aria-live="polite"
                aria-label="질문과 답변"
                aria-relevant="additions"
                tabIndex={0}
              >
                {messages.map((message) => (
                  <div key={message.id} className={`help-chat-message ${message.role}`}>
                    <span className="help-chat-speaker">
                      {message.role === 'user' ? '나' : 'FLOW'}
                    </span>
                    <div className="help-chat-bubble">
                      {message.paragraphs.map((paragraph, index) => (
                        <p key={index}>{paragraph}</p>
                      ))}
                      {message.source && (
                        <small className="help-chat-source">
                          {message.scope ? `${message.scope} · ` : ''}
                          {message.source}
                          {message.asOf
                            ? ` · ${new Date(message.asOf).toLocaleString('ko-KR')}`
                            : ''}
                        </small>
                      )}
                      {message.retryQuestion && (
                        <button
                          className="help-chat-retry"
                          type="button"
                          disabled={busy}
                          onClick={() => void ask(message.retryQuestion!, true)}
                        >
                          같은 질문 다시 보내기
                        </button>
                      )}
                      {message.link && <Link to={message.link.to}>{message.link.label} →</Link>}
                    </div>
                  </div>
                ))}
              </div>
              <div className="help-chat-suggestions" aria-label="추천 질문">
                {suggested.map((article) => (
                  <button
                    type="button"
                    key={article.id}
                    disabled={busy || !ready || !!pending.current}
                    onClick={() => void ask(article.question)}
                  >
                    {article.label}
                  </button>
                ))}
              </div>
              <form
                className="help-chat-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  void ask(question);
                }}
              >
                <input
                  ref={input}
                  aria-label="챗봇에게 질문하기"
                  placeholder="예: 지난달 카페에 얼마 썼어?"
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  maxLength={400}
                  autoComplete="off"
                  disabled={!ready || !!pending.current}
                />
                <button
                  type="submit"
                  aria-label="질문 보내기"
                  disabled={busy || !ready || !!pending.current || !question.trim()}
                >
                  <Icon name="send" size={20} />
                </button>
              </form>
            </>
          )}
          {busy && (
            <p className="help-chat-pending" role="status">
              대화를 확인하고 있어요...
            </p>
          )}
          <div className="help-chat-footer">
            <span>종료 후 요약·문답 보관 · 최근 10개</span>
            <Link to="/help">전체 이용안내</Link>
          </div>
        </section>
      )}
      <button
        ref={launcher}
        className="help-chat-launcher"
        type="button"
        aria-label={open ? '금융 도우미 닫기' : '금융 도우미 열기'}
        aria-expanded={open}
        aria-controls={open ? 'help-chat-dialog' : undefined}
        title={open ? '챗봇 닫기' : '궁금한 점을 물어보세요'}
        onClick={() => {
          if (open) close();
          else setOpen(true);
        }}
      >
        <Icon name={open ? 'close' : 'robot'} size={29} />
      </button>
    </div>
  );
}
