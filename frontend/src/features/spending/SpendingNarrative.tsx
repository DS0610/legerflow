import type { MyDataNarrative } from '../../api/client.ts';
import { formatWon } from '../accounts/opening-key.ts';
import './report.css';

function highlightedText(text: string) {
  return text.split(/([+-]?\d[\d,]*(?:\.\d+)?\s*(?:원|%))/g).map((part, index) =>
    /^[+-]?\d[\d,]*(?:\.\d+)?\s*(?:원|%)$/.test(part) ? (
      <strong className="report-emphasis" key={index}>
        {part}
      </strong>
    ) : (
      part
    ),
  );
}

function paragraphHeading(text: string): string {
  if (/가정|줄이면|절약|감축/.test(text)) return '조정해 볼 지출';
  if (/카테고리|분류|차지|상쇄/.test(text)) return '변화의 중심';
  if (/일별|하루|가장 컸/.test(text)) return '눈여겨볼 소비 흐름';
  if (/전월|총소비|기록된 소비/.test(text)) return '전월과 달라진 점';
  return '함께 살펴보기';
}

export function SpendingNarrative({ report }: { report: MyDataNarrative }) {
  const drivers = report.change_drivers;
  const net = drivers.available
    ? BigInt(drivers.gross_increase) - BigInt(drivers.gross_decrease)
    : null;
  const direction =
    net === null ? 'neutral' : net > 0n ? 'increase' : net < 0n ? 'decrease' : 'neutral';
  const primary = drivers.primary_driver;
  const scenario = report.saving_scenarios[0];
  const options = scenario
    ? report.saving_scenarios.filter((item) => item.category === scenario.category)
    : [];
  const savings = options.map((item) => BigInt(item.saving));
  const minimum = savings.reduce((min, value) => (value < min ? value : min), savings[0] ?? 0n);
  const maximum = savings.reduce((max, value) => (value > max ? value : max), 0n);
  const status = report.status === 'generated' ? 'AI 분석' : '소비 기록 요약';

  return (
    <section className="spending-narrative" aria-labelledby="spending-narrative-title">
      <div className="report-heading">
        <div>
          <span className="report-kicker">SPENDING BRIEF</span>
          <h3 id="spending-narrative-title">소비 흐름 리포트</h3>
          <p>핵심 변화부터 확인하고, 내 지출에 맞는 조정 방법을 살펴보세요.</p>
        </div>
        <span className="report-status">{status}</span>
      </div>

      <dl className="report-highlights">
        <div className={`report-highlight ${direction}`}>
          <dt>전월 대비 소비 변화</dt>
          <dd>
            {net === null ? '비교 기록 부족' : `${net > 0n ? '+' : ''}${formatWon(net.toString())}`}
          </dd>
          <dd className="report-metric-note">
            {report.comparison_basis === 'same_days'
              ? `두 달의 첫 ${report.comparison_days}일 기준`
              : report.comparison_basis === 'unavailable'
                ? '아직 시작되지 않은 기간'
                : '각 달 전체 기간 기준'}
          </dd>
        </div>
        <div className="report-highlight">
          <dt>소비 변화의 주요 항목</dt>
          <dd>
            {primary?.category ?? (drivers.available ? '항목별 변동 없음' : '확인할 기록 부족')}
          </dd>
          <dd className="report-metric-note">
            {primary?.change_amount
              ? `전월보다 ${formatWon((BigInt(primary.change_amount) < 0n ? -BigInt(primary.change_amount) : BigInt(primary.change_amount)).toString())} ${BigInt(primary.change_amount) > 0n ? '증가' : '감소'}`
              : '비교 가능한 소비 기록이 기준입니다.'}
          </dd>
        </div>
        <div className="report-highlight saving">
          <dt>줄여볼 수 있는 소비</dt>
          <dd>
            {scenario
              ? `${formatWon(minimum.toString())}${minimum === maximum ? '' : ` ~ ${formatWon(maximum.toString())}`}`
              : '조정할 항목 살펴보기'}
          </dd>
          <dd className="report-metric-note">
            {scenario
              ? `${scenario.category} 소비 ${options.map((item) => `${item.reduction_percent}%`).join(' · ')} 감축 가정`
              : '필수 지출 여부를 먼저 확인해 보세요.'}
          </dd>
        </div>
      </dl>

      <div className="report-reading-grid" aria-live="polite">
        {report.paragraphs.map((paragraph, index) => (
          <article
            className={`report-reading-card${index === 0 ? ' lead' : ''}`}
            key={`${index}-${paragraph}`}
          >
            <header>
              <span className="report-order" aria-hidden="true">
                {String(index + 1).padStart(2, '0')}
              </span>
              <h4>{paragraphHeading(paragraph)}</h4>
            </header>
            <div className="report-copy">
              {paragraph
                .split(/(?<=[.!?])\s+/)
                .filter(Boolean)
                .map((sentence, sentenceIndex) => (
                  <p key={sentenceIndex}>{highlightedText(sentence)}</p>
                ))}
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
