import type { MyDataNarrative } from '../../api/client.ts';
import { formatWon } from '../accounts/opening-key.ts';
import { SpendingNarrative } from './SpendingNarrative.tsx';
import '../../../../agent/spending/ui/spending.css';

export function ReportContent({ report }: { report: MyDataNarrative }) {
  return (
    <>
      <p className="analysis-caption">
        {report.cache_status === 'historical'
          ? '지난 리포트'
          : report.cache_status === 'cached'
            ? '저장된 리포트'
            : '새로 작성한 리포트'}{' '}
        · 작성{' '}
        <time dateTime={report.generated_at}>
          {new Date(report.generated_at).toLocaleString('ko-KR', {
            timeZone: 'Asia/Seoul',
            hour12: false,
          })}
        </time>
        <br />
        {report.month} · {report.previous_month} 비교
        {report.comparison_basis === 'same_days'
          ? ` · 두 달의 첫 ${report.comparison_days}일 기준`
          : report.comparison_basis === 'unavailable'
            ? ' · 아직 시작되지 않은 기간'
            : ' · 각 달 전체 기간 기준'}
      </p>
      {report.category_comparisons.length > 0 ? (
        <div className="analysis-data-table">
          <h3>카테고리별 전월 비교 수치</h3>
          <div className="report-comparison-table">
            <table>
              <caption>리포트와 같은 비교 기간의 소비 금액</caption>
              <thead>
                <tr>
                  <th scope="col">카테고리</th>
                  <th scope="col">{report.previous_month}</th>
                  <th scope="col">{report.month}</th>
                  <th scope="col">증감액</th>
                  <th scope="col">증감률</th>
                </tr>
              </thead>
              <tbody>
                {report.category_comparisons.map((item) => (
                  <tr key={item.category}>
                    <th scope="row">{item.category}</th>
                    <td>{formatWon(item.previous_amount)}</td>
                    <td>{formatWon(item.current_amount)}</td>
                    <td>
                      {item.change_amount === null
                        ? '비교 불가'
                        : `${BigInt(item.change_amount) > 0n ? '+' : ''}${formatWon(item.change_amount)}`}
                    </td>
                    <td>
                      {item.change_percent === null ? '계산 불가' : `${item.change_percent}%`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>전월 해당 카테고리의 소비가 없으면 증감률을 계산하지 않습니다.</p>
        </div>
      ) : (
        <p>조회 기간에 카테고리별 소비 기록이 없습니다.</p>
      )}
      <SpendingNarrative report={report} />

      <small className="analysis-caption">
        {report.status === 'generated'
          ? 'AI가 조회한 소비 기록을 바탕으로 작성했어요.'
          : report.status === 'fallback'
            ? 'AI 응답을 사용할 수 없어 조회 수치로 작성했어요.'
            : '조회 수치로 작성한 리포트예요.'}{' '}
        절약 금액은 선택 월의 관측 {report.savings_observed_days}일 소비를 줄인다고 가정한 값입니다.
        실제 조정 가능성은 필수 지출 여부에 따라 달라요.
      </small>
    </>
  );
}
