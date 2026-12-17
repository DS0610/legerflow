import { useEffect, useState } from 'react';
import type { SpendingReport } from './types.ts';
import './spending.css';

const won = (value: string) => `${BigInt(value).toLocaleString('ko-KR')}원`;
const height = (value: string, max: bigint) =>
  max > 0n ? Number((BigInt(value) * 10000n) / max) / 100 : 0;

export function SpendingDashboard({
  month,
  loadReport,
  onSelectMonth,
}: {
  month: string;
  loadReport: (month: string) => Promise<SpendingReport>;
  onSelectMonth: (month: string) => void;
}) {
  const [report, setReport] = useState<SpendingReport | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setBusy(true);
    setReport(null);
    setError('');
    void loadReport(month)
      .then((result) => {
        if (!cancelled) setReport(result);
      })
      .catch((err: unknown) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : '소비 분석을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [month, loadReport, retry]);
  const monthlyMax =
    report?.monthly.reduce(
      (max, point) => (BigInt(point.amount) > max ? BigInt(point.amount) : max),
      0n,
    ) || 0n;
  const dailyMax =
    report?.daily.reduce(
      (max, point) => (BigInt(point.amount) > max ? BigInt(point.amount) : max),
      0n,
    ) || 0n;
  const comparison = report?.comparison_basis === 'same_days' ? '전월 같은 기간' : '전월';
  return (
    <section className="spending-agent" aria-busy={busy} aria-label="소비 분석 대시보드">
      <div className="panel spending-panel">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">SPENDING INSIGHTS</span>
            <h2>소비 패턴 살펴보기</h2>
          </div>
          <span className="badge">{month}</span>
        </div>
        {busy && <p role="status">소비 기록을 분석하고 있어요.</p>}
        {error && (
          <p className="notice error" role="alert">
            {error}{' '}
            <button
              className="button button-secondary"
              onClick={() => setRetry((value) => value + 1)}
            >
              다시 분석
            </button>
          </p>
        )}
        {report && (
          <>
            <p className="analysis-caption">
              이체·가상 충전을 제외한 소비 기록입니다.{' '}
              {report.comparison_basis === 'same_days'
                ? `${report.as_of_date}까지의 소비입니다. 증감률은 두 달의 첫 ${report.comparison_days}일 기록끼리 비교합니다.`
                : report.comparison_basis === 'unavailable'
                  ? '아직 시작되지 않은 기간입니다.'
                  : '이전 달 전체 기간과 비교합니다.'}
            </p>
            <div className="analysis-metrics">
              <article>
                <span>{comparison} 대비</span>
                <strong
                  className={
                    report.change_amount && BigInt(report.change_amount) > 0n
                      ? 'analysis-increase'
                      : ''
                  }
                >
                  {report.change_percent === null
                    ? '비교 기록 없음'
                    : `${BigInt(report.change_amount || '0') > 0n ? '+' : ''}${report.change_percent}%`}
                </strong>
                <small>
                  {report.change_amount === null
                    ? '이전 비교 기간의 소비 기록이 필요해요.'
                    : `${BigInt(report.change_amount) > 0n ? '+' : ''}${won(report.change_amount)}`}
                </small>
              </article>
              <article>
                <span>하루 평균 소비</span>
                <strong>{won(report.daily_average)}</strong>
                <small>{report.elapsed_days}일 기준 · 소비 없는 날 포함</small>
              </article>
              <article>
                <span>한 번에 평균</span>
                <strong>{won(report.average_transaction)}</strong>
                <small>{report.count}건 기준 · 원 단위 반올림</small>
              </article>
              <article>
                <span>가장 큰 소비</span>
                <strong>{won(report.largest_transaction)}</strong>
                <small>선택한 기간의 단일 거래</small>
              </article>
            </div>
            <div className="analysis-insights">
              {report.insights.map((insight) => (
                <article key={insight.title} className={`analysis-insight ${insight.tone}`}>
                  <h3>{insight.title}</h3>
                  <p>{insight.description}</p>
                </article>
              ))}
            </div>
          </>
        )}
      </div>
      {report && (
        <>
          <div className="analysis-grid">
            <section className="panel spending-panel">
              <h2>최근 6개월 소비</h2>
              <p className="analysis-caption">
                월별 막대를 눌러 해당 월을 살펴보세요. 진행 중인 달은 현재까지의 금액입니다.
              </p>
              <div className="analysis-months">
                {report.monthly.map((point) => (
                  <button
                    type="button"
                    key={point.label}
                    onClick={() => onSelectMonth(point.label)}
                    aria-pressed={point.label === month}
                    aria-label={`${point.label} 소비 ${won(point.amount)}, ${point.count}건`}
                  >
                    <span className="analysis-month-track" aria-hidden="true">
                      <span style={{ height: `${height(point.amount, monthlyMax)}%` }} />
                    </span>
                    <small>{point.label.slice(2)}</small>
                    <span className="analysis-month-amount">{won(point.amount)}</span>
                  </button>
                ))}
              </div>
              <details className="analysis-data-table">
                <summary>월별 수치 보기</summary>
                <table>
                  <thead>
                    <tr>
                      <th>월</th>
                      <th>소비</th>
                      <th>건수</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.monthly.map((point) => (
                      <tr key={point.label}>
                        <th>{point.label}</th>
                        <td>{won(point.amount)}</td>
                        <td>{point.count}건</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            </section>
            <section className="panel spending-panel">
              <h2>주요 소비처</h2>
              <p className="analysis-caption">지출 금액이 큰 순서로 최대 5곳을 보여드려요.</p>
              {report.merchants.length ? (
                <ol className="analysis-merchants">
                  {report.merchants.map((point) => (
                    <li key={point.merchant}>
                      <div>
                        <strong>{point.merchant}</strong>
                        <small>{point.count}건</small>
                      </div>
                      <strong>{won(point.amount)}</strong>
                    </li>
                  ))}
                </ol>
              ) : (
                <p>소비 기록이 없습니다.</p>
              )}
            </section>
          </div>
          <section className="panel spending-panel">
            <h2>어디에 썼을까요?</h2>
            {report.categories.length ? (
              <ul className="category-list">
                {report.categories.map((point) => (
                  <li key={point.category}>
                    <div>
                      <strong>{point.category}</strong>
                      <span>
                        {won(point.amount)} · {point.share_percent}%
                      </span>
                    </div>
                    <div className="spending-track" aria-hidden="true">
                      <span style={{ width: `${point.share_percent}%` }} />
                    </div>
                    <small className="analysis-caption">
                      {report.previous_count === 0
                        ? '전월 비교 기록 없음'
                        : `${report.comparison_basis === 'same_days' ? `전월 1~${report.comparison_days}일` : '전월'} ${won(point.previous_amount)}`}
                    </small>
                  </li>
                ))}
              </ul>
            ) : (
              <p>이 기간에 기록된 소비가 없습니다.</p>
            )}
          </section>
          <section className="panel spending-panel">
            <h2>일별 소비 흐름</h2>
            <p className="analysis-caption">각 막대에서 날짜와 금액을 확인할 수 있습니다.</p>
            {report.daily.length ? (
              <>
                <div className="analysis-days">
                  {report.daily.map((point) => (
                    <div
                      key={point.label}
                      title={`${point.label} · ${won(point.amount)} · ${point.count}건`}
                      aria-label={`${point.label} 소비 ${won(point.amount)}`}
                    >
                      <div className="analysis-day-track">
                        <span style={{ height: `${height(point.amount, dailyMax)}%` }} />
                      </div>
                      <small>
                        {Number(point.label.slice(-2)) % 5 === 0 || point.label.endsWith('-01')
                          ? point.label.slice(-2)
                          : ''}
                      </small>
                    </div>
                  ))}
                </div>
                <details className="analysis-data-table">
                  <summary>일별 수치 보기</summary>
                  <table>
                    <thead>
                      <tr>
                        <th>날짜</th>
                        <th>소비</th>
                        <th>건수</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.daily.map((point) => (
                        <tr key={point.label}>
                          <th>{point.label}</th>
                          <td>{won(point.amount)}</td>
                          <td>{point.count}건</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            ) : (
              <p>표시할 기간이 없습니다.</p>
            )}
          </section>
        </>
      )}
    </section>
  );
}
