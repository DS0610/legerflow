import { useEffect, useRef, useState } from 'react';
import { ledgerApi } from '../../api/client.ts';
import type { Transaction, TransactionFilters } from '../../api/client.ts';
import { useAuth } from '../../app/AuthProvider.tsx';
import { TransactionList } from './TransactionList.tsx';
import { defaultFilters, filterError } from './filters.ts';

export function TransactionHistory({
  accountId,
  month,
  reload = 0,
}: {
  accountId?: string;
  month?: string;
  reload?: number;
}) {
  const { store } = useAuth();
  const [draft, setDraft] = useState<TransactionFilters>(() => defaultFilters(month));
  const [filters, setFilters] = useState<TransactionFilters>(() => defaultFilters(month));
  const [items, setItems] = useState<Transaction[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [inputError, setInputError] = useState('');
  const [retry, setRetry] = useState(0);
  const generation = useRef(0);
  const loading = useRef(false);
  useEffect(() => {
    const current = ++generation.current;
    loading.current = true;
    setBusy(true);
    setError('');
    setItems([]);
    setCursor(null);
    const request = store.authorized((token) =>
      accountId
        ? ledgerApi.transactions(token, accountId, undefined, filters)
        : ledgerApi.history(token, filters),
    );
    void request
      .then((result) => {
        if (generation.current === current) {
          setItems(result.items);
          setCursor(result.next_cursor);
        }
      })
      .catch((err: unknown) => {
        if (generation.current === current)
          setError(err instanceof Error ? err.message : '내역을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (generation.current === current) {
          setBusy(false);
          loading.current = false;
        }
      });
    return () => {
      generation.current++;
    };
  }, [store, accountId, filters, reload, retry]);
  async function more() {
    if (!cursor || loading.current) return;
    const current = generation.current;
    loading.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await store.authorized((token) =>
        accountId
          ? ledgerApi.transactions(token, accountId, cursor, filters)
          : ledgerApi.history(token, filters, cursor),
      );
      if (generation.current === current) {
        setItems((previous) => [
          ...previous,
          ...result.items.filter(
            (item) =>
              !previous.some((old) => old.id === item.id && old.account_id === item.account_id),
          ),
        ]);
        setCursor(result.next_cursor);
      }
    } catch (err) {
      if (generation.current === current)
        setError(err instanceof Error ? err.message : '내역을 불러오지 못했습니다.');
    } finally {
      if (generation.current === current) {
        setBusy(false);
        loading.current = false;
      }
    }
  }
  function field(name: keyof TransactionFilters, value: string) {
    setDraft((previous) => ({ ...previous, [name]: value }));
  }
  return (
    <section className="panel spending-panel" aria-busy={busy}>
      <div className="panel-heading">
        <h2>거래 내역 검색</h2>
        <span className="subtle-label">
          {items.length}건 표시{cursor ? ' · 더 보기 가능' : ''}
        </span>
      </div>
      {!accountId && (
        <p className="transaction-filter-caption">
          모든 내 계좌의 내역을 검색합니다. 아래 조건은 거래 목록에만 적용되며, 위 소비 분석은 조회
          월 기준입니다.
        </p>
      )}
      <form
        className="transaction-filters"
        onSubmit={(event) => {
          event.preventDefault();
          const issue = filterError(draft);
          setInputError(issue);
          if (!issue) setFilters({ ...draft, q: draft.q?.trim() });
        }}
      >
        <label>
          시작일
          <input
            type="date"
            min="1970-01-01"
            max="9998-12-31"
            value={draft.date_from || ''}
            onChange={(event) => field('date_from', event.target.value)}
          />
        </label>
        <label>
          종료일
          <input
            type="date"
            min="1970-01-01"
            max="9998-12-31"
            value={draft.date_to || ''}
            onChange={(event) => field('date_to', event.target.value)}
          />
        </label>
        <label>
          입출금
          <select
            value={draft.direction || 'all'}
            onChange={(event) => field('direction', event.target.value)}
          >
            <option value="all">전체</option>
            <option value="in">입금</option>
            <option value="out">출금</option>
          </select>
        </label>
        <label>
          최소 금액 (원)
          <input
            inputMode="numeric"
            pattern="0|[1-9][0-9]*"
            maxLength={20}
            placeholder="예) 1000"
            value={draft.min_amount || ''}
            onChange={(event) => field('min_amount', event.target.value)}
          />
        </label>
        <label>
          최대 금액 (원)
          <input
            inputMode="numeric"
            pattern="0|[1-9][0-9]*"
            maxLength={20}
            placeholder="예) 50000"
            value={draft.max_amount || ''}
            onChange={(event) => field('max_amount', event.target.value)}
          />
        </label>
        <label>
          가맹점·거래명
          <input
            type="search"
            maxLength={100}
            placeholder="예) 카페, 내 통장끼리 이체"
            value={draft.q || ''}
            onChange={(event) => field('q', event.target.value)}
          />
        </label>
        <div className="transaction-filter-actions">
          <button className="button button-primary" disabled={busy}>
            검색
          </button>
          <button
            className="button button-secondary"
            type="button"
            disabled={busy}
            onClick={() => {
              const initial = defaultFilters(month);
              setDraft(initial);
              setFilters(initial);
              setInputError('');
            }}
          >
            초기화
          </button>
        </div>
      </form>
      <p className="transaction-filter-caption">
        금액은 입금·출금의 부호를 제외한 금액으로 검색합니다. 날짜는 한국 시간 기준입니다.
      </p>
      {inputError && (
        <p className="notice error" role="alert">
          {inputError}
        </p>
      )}
      {error && (
        <p className="notice error" role="alert">
          {error}{' '}
          <button
            className="button button-secondary"
            disabled={busy}
            onClick={() => setRetry((value) => value + 1)}
          >
            다시 조회
          </button>
        </p>
      )}
      {busy && <p role="status">거래 내역을 확인하고 있어요.</p>}
      {!busy && !error && !items.length && <p>조건에 맞는 거래 내역이 없습니다.</p>}
      <TransactionList items={items} />
      {cursor && (
        <button className="button button-secondary" disabled={busy} onClick={() => void more()}>
          내역 더 보기
        </button>
      )}
    </section>
  );
}
