import { useEffect, useRef, useState } from 'react';
import type { MyDataNarrative, MyDataReportResponse } from '../../api/client.ts';
import { Link } from 'react-router';
import { ReportContent } from './ReportContent.tsx';
import { waitForReport } from './report-request.ts';

export function MyDataReport({
  month,
  loadReport,
}: {
  month: string;
  loadReport: (month: string, force?: boolean) => Promise<MyDataReportResponse>;
}) {
  const [report, setReport] = useState<MyDataNarrative | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const forceNext = useRef(false);
  const pending = useRef<{
    month: string;
    loader: typeof loadReport;
    promise: Promise<MyDataReportResponse>;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    setBusy(true);
    setError('');
    setReport(null);
    // Reuse the in-flight call when React development mode re-runs an effect.
    if (
      !pending.current ||
      pending.current.month !== month ||
      pending.current.loader !== loadReport
    ) {
      const force = forceNext.current;
      forceNext.current = false;
      pending.current = { month, loader: loadReport, promise: loadReport(month, force) };
    }
    const job = pending.current.promise;
    void waitForReport(
      job,
      () => loadReport(month),
      () => !cancelled,
    )
      .then((result) => {
        if (!cancelled && result) setReport(result);
      })
      .catch((err: unknown) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : '소비 리포트를 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [month, loadReport, retry]);

  const current = report?.month === month ? report : null;
  return (
    <section className="panel spending-panel" aria-label="월별 소비 리포트" aria-busy={busy}>
      <div className="panel-heading">
        <div>
          <span className="eyebrow">MONTHLY REPORT</span>
          <h2>전월과 비교한 소비 리포트</h2>
        </div>
        <div className="report-actions">
          <button
            className="button button-secondary"
            type="button"
            disabled={busy}
            onClick={() => {
              forceNext.current = true;
              pending.current = null;
              setRetry((value) => value + 1);
            }}
          >
            다시 분석
          </button>
          <Link
            className="button button-secondary"
            to={`/spending-reports?month=${encodeURIComponent(month)}`}
          >
            작성 이력 보기
          </Link>
        </div>
      </div>
      {busy && <p role="status">{month} 소비와 전월 기록을 읽고 리포트를 작성하고 있어요.</p>}
      {error && (
        <p className="notice error" role="alert">
          {error}{' '}
          <button
            className="button button-secondary"
            onClick={() => {
              pending.current = null;
              setRetry((value) => value + 1);
            }}
          >
            다시 작성
          </button>
        </p>
      )}
      {!busy && current && <ReportContent report={current} />}
    </section>
  );
}
