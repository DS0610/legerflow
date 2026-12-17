import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { ledgerApi } from '../api/client.ts';
import type { MyDataNarrative, ReportHistoryEntry } from '../api/client.ts';
import { useAuth } from '../app/AuthProvider.tsx';
import { AppShell } from '../components/AppShell.tsx';
import { ReportContent } from '../features/spending/ReportContent.tsx';
import '../features/spending/report-library.css';

function timestamp(value: string): string {
  return new Date(value).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', hour12: false });
}

export function SpendingReportsPage() {
  const { store } = useAuth();
  const { id } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const month = search.get('month') ?? '';
  const validMonth =
    !month ||
    (/^\d{4}-(0[1-9]|1[0-2])$/.test(month) &&
      Number(month.slice(0, 4)) >= 1970 &&
      Number(month.slice(0, 4)) <= 9998);
  const query = month && validMonth ? `?${new URLSearchParams({ month })}` : '';
  const [entries, setEntries] = useState<ReportHistoryEntry[]>([]);
  const [selected, setSelected] = useState<MyDataNarrative | null>(null);
  const [listBusy, setListBusy] = useState(true);
  const [detailBusy, setDetailBusy] = useState(false);
  const [listError, setListError] = useState('');
  const [detailError, setDetailError] = useState('');
  const [reload, setReload] = useState(0);

  useEffect(() => {
    document.title = '소비 리포트 · FLOW';
  }, []);
  useEffect(() => {
    let cancelled = false;
    setEntries([]);
    setListError('');
    if (!validMonth) {
      setListBusy(false);
      setListError('조회 월은 1970년 1월부터 9998년 12월 사이로 선택해 주세요.');
      return;
    }
    setListBusy(true);
    void store
      .authorized((token) => ledgerApi.reportHistory(token, month || undefined))
      .then((result) => {
        if (!cancelled) setEntries(result.items);
      })
      .catch((error: unknown) => {
        if (!cancelled)
          setListError(error instanceof Error ? error.message : '작성 이력을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!cancelled) setListBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [store, month, validMonth, reload]);

  useEffect(() => {
    let cancelled = false;
    setSelected(null);
    setDetailError('');
    if (!id) {
      setDetailBusy(false);
      return;
    }
    setDetailBusy(true);
    void store
      .authorized((token) => ledgerApi.savedReport(token, id))
      .then((result) => {
        if (!cancelled) setSelected(result);
      })
      .catch((error: unknown) => {
        if (!cancelled)
          setDetailError(error instanceof Error ? error.message : '리포트를 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!cancelled) setDetailBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [store, id, reload]);

  return (
    <AppShell title="소비 리포트">
      <div className="page-heading">
        <div>
          <span className="eyebrow">REPORT LIBRARY</span>
          <h1>소비 리포트</h1>
          <p>월별로 작성한 리포트와 당시의 소비 흐름을 모아보세요.</p>
        </div>
        <Link className="button button-secondary" to="/my-data">
          마이데이터에서 분석하기
        </Link>
      </div>
      <div className="report-library-toolbar">
        <label className="month-picker">
          조회 월
          <input
            aria-label="리포트 조회 월"
            type="month"
            min="1970-01"
            max="9998-12"
            value={validMonth ? month : ''}
            onChange={(event) =>
              navigate(
                event.target.value
                  ? `/spending-reports?month=${encodeURIComponent(event.target.value)}`
                  : '/spending-reports',
              )
            }
          />
        </label>
        <button
          type="button"
          className="button button-secondary"
          onClick={() => navigate('/spending-reports')}
          disabled={!month}
        >
          전체 월
        </button>
        <button
          type="button"
          className="button button-secondary"
          disabled={listBusy || detailBusy}
          onClick={() => setReload((value) => value + 1)}
        >
          목록 새로고침
        </button>
      </div>
      <div className="report-library-layout">
        <section
          className="panel report-library-list"
          aria-label="소비 리포트 작성 이력"
          aria-busy={listBusy}
        >
          <div className="panel-heading">
            <h2>{month && validMonth ? `${month} 작성 이력` : '최근 작성 이력'}</h2>
            <span className="badge">최근 10개</span>
          </div>
          {listBusy && <p role="status">작성 이력을 불러오고 있어요.</p>}
          {listError && (
            <p className="notice error" role="alert">
              {listError}
            </p>
          )}
          {!listBusy && !listError && !entries.length && (
            <div className="report-library-empty">
              <h3>아직 저장된 리포트가 없어요</h3>
              <p>
                {month
                  ? '다른 월을 선택하거나 마이데이터에서 이 달의 리포트를 확인해 보세요.'
                  : '마이데이터에서 소비를 분석하면 이곳에 리포트가 저장됩니다.'}
              </p>
              <Link to="/my-data">마이데이터로 이동</Link>
            </div>
          )}
          <ul>
            {entries.map((entry) => (
              <li key={entry.id}>
                <Link
                  to={`/spending-reports/${encodeURIComponent(entry.id)}${query}`}
                  aria-current={id === entry.id ? 'page' : undefined}
                >
                  <span className="report-library-month">{entry.month} 소비 리포트</span>
                  <time dateTime={entry.generated_at}>{timestamp(entry.generated_at)}</time>
                  <span className="report-library-kind">
                    {entry.status === 'generated' ? 'AI 분석' : '소비 기록 요약'}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
        <section
          className="panel spending-panel report-library-detail"
          aria-label="저장된 소비 리포트 내용"
          aria-busy={detailBusy}
        >
          {detailBusy && <p role="status">저장된 리포트를 불러오고 있어요.</p>}
          {detailError && (
            <p className="notice error" role="alert">
              {detailError}
            </p>
          )}
          {!id && (
            <div className="report-library-empty">
              <span className="eyebrow">SAVED INSIGHTS</span>
              <h2>다시 살펴볼 리포트를 선택하세요</h2>
              <p>작성 월과 시각을 선택하면 당시의 비교 수치와 분석 내용을 확인할 수 있어요.</p>
            </div>
          )}
          {!detailBusy && selected && (
            <>
              <div className="panel-heading">
                <h2>{selected.month} 소비 리포트</h2>
                <Link to={`/spending-reports${query}`}>선택 해제</Link>
              </div>
              <p className="report-library-snapshot">
                {timestamp(selected.generated_at)}에 작성한 기록입니다. 아래 수치는 작성 당시를
                기준으로 합니다.
              </p>
              <ReportContent report={selected} />
            </>
          )}
        </section>
      </div>
    </AppShell>
  );
}
