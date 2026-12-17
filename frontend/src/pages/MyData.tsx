import { useCallback, useEffect, useRef, useState } from 'react';
import { SpendingDashboard } from '@agent/spending';
import { DemoSpendingData } from '../features/spending/DemoSpendingData.tsx';
import { MyDataReport } from '../features/spending/MyDataReport.tsx';
import { seoulMonth } from '../features/spending/period.ts';
import { TransactionHistory } from '../features/transactions/TransactionHistory.tsx';
import { ledgerApi } from '../api/client.ts';
import type { DemoSpendingResult, MyData } from '../api/client.ts';
import { useAuth } from '../app/AuthProvider.tsx';
import { AppShell } from '../components/AppShell.tsx';
import { formatWon } from '../features/accounts/opening-key.ts';

export function MyDataPage() {
  const { store, user } = useAuth();
  const loadAnalysis = useCallback(
    (selected: string) => store.authorized((token) => ledgerApi.analysis(token, selected)),
    [store],
  );
  const [month, setMonth] = useState('');
  const [data, setData] = useState<MyData | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [seedNotice, setSeedNotice] = useState('');
  const seedJobs = useRef(new Map<string, Promise<DemoSpendingResult>>());
  const loadNarrative = useCallback(
    (selected: string, force = false) =>
      store.authorized((token) =>
        force ? ledgerApi.refreshReport(token, selected) : ledgerApi.report(token, selected),
      ),
    // A new sample-data generation must also refresh the report for the same month.
    [store, reload],
  );
  useEffect(() => {
    document.title = '마이데이터 · FLOW';
    let cancelled = false;
    setBusy(true);
    setError('');
    setData(null);
    async function load() {
      let result = await store.authorized((token) => ledgerApi.summary(token, month || undefined));
      if (
        !cancelled &&
        user?.role === 'CUSTOMER' &&
        result.month === seoulMonth() &&
        result.expense_count === 0
      ) {
        const key = `${user.id}:${result.month}`;
        try {
          const capabilities = await store.authorized(ledgerApi.capabilities);
          if (!cancelled && capabilities.development_demo_data) {
            let job = seedJobs.current.get(key);
            if (!job) {
              job = store.authorized((token) => ledgerApi.seedSpending(token, true));
              seedJobs.current.set(key, job);
            }
            const seeded = await job;
            if (!cancelled) {
              if (seeded.created > 0)
                setSeedNotice(
                  `${result.month} 소비 기록이 없어 오늘까지의 가상 거래를 DB에 추가했습니다.`,
                );
              result = await store.authorized((token) => ledgerApi.summary(token, result.month));
            }
          }
        } catch (err) {
          seedJobs.current.delete(key);
          if (!cancelled)
            setSeedNotice(
              err instanceof Error
                ? `현재 월 더미 데이터 생성: ${err.message}`
                : '가상 소비 데이터 생성으로 다시 시도해 주세요.',
            );
        }
      }
      if (!cancelled) setData(result);
    }
    void load()
      .catch((err: unknown) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : '소비 정보를 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [store, user?.id, user?.role, month, reload]);
  return (
    <AppShell title="마이데이터">
      <div className="page-heading">
        <div>
          <span className="eyebrow">MY MONEY STORY</span>
          <h1>내 돈의 흐름</h1>
          <p>내 계좌의 수입과 소비를 월별로 살펴보세요.</p>
        </div>
        <label className="month-picker">
          조회 월
          <input
            aria-label="조회 월"
            type="month"
            min="1970-01"
            max="9998-12"
            value={month || data?.month || ''}
            onChange={(event) => setMonth(event.target.value)}
          />
        </label>
      </div>
      {seedNotice && (
        <p className="notice" role="status">
          {seedNotice}
        </p>
      )}
      {busy && <p role="status">돈의 흐름을 확인하고 있어요.</p>}
      {error && (
        <div className="notice error" role="alert">
          {error}{' '}
          <button className="button button-secondary" onClick={() => setReload((v) => v + 1)}>
            다시 조회
          </button>
        </div>
      )}
      {data && (
        <>
          <DemoSpendingData
            onCreated={(result) => {
              setSeedNotice(
                result.created
                  ? `가상 거래 ${result.created}건을 DB에 저장했습니다. 최근 6개월과 이번 달의 샘플 소비를 확인해 보세요.`
                  : '가상 데이터가 이미 저장되어 있습니다. 중복 생성하지 않고 다시 조회합니다.',
              );
              setReload((value) => value + 1);
            }}
          />
          {data.profile && (
            <section className="panel persona-banner">
              <span className="badge">
                {data.profile.synthetic ? '가상 사용자 · 합성 데이터' : '내 프로필'}
              </span>
              <h2>{data.profile.display_name}</h2>
              <p>{data.profile.occupation}</p>
              <p>{data.profile.description}</p>
              {data.profile.synthetic && (
                <small>실제 금융기관 연동이나 실제 결제 내역이 아닙니다.</small>
              )}
            </section>
          )}
          <div className="summary-grid">
            <article className="summary-card">
              <div>
                <span className="summary-label">현재 총 잔액</span>
                <strong>{formatWon(data.total_balance)}</strong>
                <small>조회 월과 관계없는 현재 잔액</small>
              </div>
            </article>
            <article className="summary-card">
              <div>
                <span className="summary-label">{data.month} 수입</span>
                <strong className="income-text">{formatWon(data.income)}</strong>
                <small>가상 충전·통장 간 이동 제외</small>
              </div>
            </article>
            <article className="summary-card">
              <div>
                <span className="summary-label">{data.month} 소비</span>
                <strong>{formatWon(data.expense)}</strong>
                <small>{data.expense_count}건의 소비</small>
              </div>
            </article>
          </div>
          <SpendingDashboard
            month={data.month}
            loadReport={loadAnalysis}
            onSelectMonth={setMonth}
          />
          <section className="panel spending-panel">
            <p className="subtle-label">
              월 수입 − 소비: {formatWon(data.net_income)} · 이체와 가상 충전은 소비에서 제외합니다.
            </p>
          </section>
          <MyDataReport month={data.month} loadReport={loadNarrative} />
          <TransactionHistory key={data.month} month={data.month} />
        </>
      )}
    </AppShell>
  );
}
