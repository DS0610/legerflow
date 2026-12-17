import { useEffect } from 'react';
import { Link } from 'react-router';
import { useAuth } from '../app/AuthProvider.tsx';
import { Icon } from '../components/Icon.tsx';
import { AppShell } from '../components/AppShell.tsx';
import { AccountsOverview } from '../pages/Accounts.tsx';

const roleNames: Record<string, string> = {
  CUSTOMER: '일반 회원',
  OPERATOR: '운영자',
  AUDITOR: '감사자',
};

export function Dashboard() {
  const { user, updatedAt, refreshing, store } = useAuth();
  useEffect(() => {
    document.title = '대시보드 · FLOW';
  }, []);
  if (!user) return null;
  const nickname = user.email?.split('@')[0] || '회원';
  const joined = new Date(user.created_at).toLocaleDateString('ko-KR', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });
  const initial = nickname.slice(0, 1).toUpperCase();

  return (
    <AppShell>
      <div className="page-heading">
        <div>
          <span className="eyebrow">MY OVERVIEW</span>
          <h1>나의 대시보드</h1>
          <p>내 계정 정보를 한눈에 확인하세요.</p>
        </div>
        <button
          className="button button-secondary"
          disabled={refreshing}
          onClick={() => {
            void store.refresh();
          }}
        >
          <Icon
            name="refresh"
            style={refreshing ? { animation: 'spin 1s linear infinite' } : undefined}
          />
          {refreshing ? '확인하는 중' : '정보 새로고침'}
        </button>
      </div>
      <section className="welcome-banner">
        <div>
          <span className="banner-tag">A LITTLE MORE FLOW</span>
          <h2>
            반가워요, {nickname}님.
            <br />
            <span>오늘도 좋은 흐름을 만들어 가요.</span>
          </h2>
          <p>나를 위한 금융 관리, 여기서 시작하세요.</p>
        </div>
        <div className="banner-art" aria-hidden="true">
          <span />
          <span />
          <span />
          <i>f.</i>
        </div>
      </section>
      <div className="summary-grid">
        <article className="summary-card">
          <span className="summary-icon">
            <Icon name="user" />
          </span>
          <div>
            <span className="summary-label">회원 구분</span>
            <strong>{roleNames[user.role] || '회원'}</strong>
          </div>
        </article>
        <article className="summary-card">
          <span className="summary-icon mint">
            <Icon name="shield" />
          </span>
          <div>
            <span className="summary-label">계정 상태</span>
            <strong className="status-text">
              <span className="status-dot" />
              {user.status === 'ACTIVE' ? '정상 이용 중' : '이용 제한'}
            </strong>
          </div>
        </article>
        <article className="summary-card">
          <span className="summary-icon sand">
            <Icon name="clock" />
          </span>
          <div>
            <span className="summary-label">FLOW와 함께한 첫날</span>
            <strong className="date-value">{joined}</strong>
          </div>
        </article>
      </div>
      <AccountsOverview />
      <section className="panel spending-panel">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">MY MONEY STORY</span>
            <h2>내 소비를 한눈에</h2>
            <p>월별 수입과 소비, 카테고리별 지출을 확인하세요.</p>
          </div>
          <Link className="button button-primary" to="/my-data">
            마이데이터 보기 →
          </Link>
        </div>
      </section>
      <div className="detail-grid">
        <section className="panel profile-panel" id="profile">
          <div className="panel-heading">
            <h2>내 회원 정보</h2>
            <Link to="/profile">내 정보 자세히 보기 →</Link>
          </div>
          <div className="profile-intro">
            <span className="avatar large">{initial}</span>
            <div>
              <strong>{nickname}</strong>
              <span>{user.email || '이메일 미등록'}</span>
            </div>
            <span className="badge">{roleNames[user.role] || '회원'}</span>
          </div>
          <dl className="profile-details">
            <div>
              <dt>이메일</dt>
              <dd>{user.email || '등록되지 않음'}</dd>
            </div>
            <div>
              <dt>가입일</dt>
              <dd>{joined}</dd>
            </div>
            <div>
              <dt>계정 상태</dt>
              <dd>{user.status === 'ACTIVE' ? '활성' : '이용 제한'}</dd>
            </div>
          </dl>
          <div className="last-updated">
            <Icon name="refresh" size={14} />
            최근 확인 {updatedAt ? new Date(updatedAt).toLocaleTimeString('ko-KR') : '—'}
          </div>
        </section>
        <section className="panel services-panel" id="services">
          <div className="panel-heading">
            <h2>FLOW로 통장 관리</h2>
            <span className="badge muted">이용 가능</span>
          </div>
          <div className="empty-wallet" aria-hidden="true">
            <Icon name="wallet" size={44} />
            <span>
              <Icon name="check" size={16} />
            </span>
          </div>
          <h3>내 돈의 흐름을 살펴보세요</h3>
          <p>
            내 통장끼리 이체하고 거래 내역을 확인하세요.
            <br />
            마이데이터에서 월별 소비도 살펴볼 수 있어요.
          </p>
          <div className="upcoming-feature">
            <span>이체하기</span>
            <Link to="/transfers/new">이용하기</Link>
          </div>
          <div className="upcoming-feature">
            <span>거래 내역 확인</span>
            <Link to="/my-data">이용하기</Link>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
