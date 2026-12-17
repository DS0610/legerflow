import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { accountsApi } from '../api/client.ts';
import type { Account } from '../api/client.ts';
import { useAuth } from '../app/AuthProvider.tsx';
import { AppShell } from '../components/AppShell.tsx';
import { Icon } from '../components/Icon.tsx';
import { formatWon } from '../features/accounts/opening-key.ts';

const roles: Record<string, string> = {
  CUSTOMER: '일반 회원',
  OPERATOR: '운영자',
  AUDITOR: '감사자',
};
const statuses: Record<string, string> = {
  ACTIVE: '정상 이용 중',
  SUSPENDED: '이용 제한',
  CLOSED: '탈퇴 계정',
};

export function ProfilePage() {
  const { user, store, refreshing, updatedAt, signingOut } = useAuth();
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [accountsUpdatedAt, setAccountsUpdatedAt] = useState<number | null>(null);
  useEffect(() => {
    document.title = '내 정보 · FLOW';
    let cancelled = false;
    setLoading(true);
    setError('');
    async function load() {
      try {
        const all: Account[] = [];
        let cursor: string | undefined;
        do {
          const page = await store.authorized((token) => accountsApi.list(token, cursor));
          if (cancelled) return;
          all.push(...page.items);
          cursor = page.next_cursor || undefined;
        } while (cursor);
        if (!cancelled) {
          setAccounts(all);
          setAccountsUpdatedAt(Date.now());
        }
      } catch (err) {
        if (!cancelled)
          setError(err instanceof Error ? err.message : '계좌 요약을 불러오지 못했습니다.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [store, reload]);
  if (!user) return null;
  const nickname = user.email?.split('@')[0] || '회원';
  const total = accounts?.reduce((sum, account) => sum + BigInt(account.balance), 0n);
  const count = (status: Account['status']) =>
    accounts?.filter((account) => account.status === status).length;

  return (
    <AppShell title="내 정보">
      <div className="page-heading">
        <div>
          <span className="eyebrow">MY PROFILE</span>
          <h1>내 정보</h1>
          <p>회원 정보와 계좌 현황, 로그인 상태를 확인하세요.</p>
        </div>
        <button
          className="button button-secondary"
          disabled={refreshing || loading}
          onClick={() => {
            void store.refresh();
            setReload((value) => value + 1);
          }}
        >
          <Icon name="refresh" />
          {refreshing || loading ? '확인 중...' : '정보 새로고침'}
        </button>
      </div>
      <div className="detail-grid profile-page-grid">
        <section className="panel profile-panel">
          <div className="panel-heading">
            <h2>회원 기본 정보</h2>
            <span className="badge">{roles[user.role] || '회원'}</span>
          </div>
          <div className="profile-intro">
            <span className="avatar large">{nickname.slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{nickname}</strong>
              <span>{user.email || '이메일 미등록'}</span>
            </div>
          </div>
          <dl className="profile-details">
            <div>
              <dt>이메일</dt>
              <dd>{user.email || '등록되지 않음'}</dd>
            </div>
            <div>
              <dt>회원 구분</dt>
              <dd>{roles[user.role] || '회원'}</dd>
            </div>
            <div>
              <dt>계정 상태</dt>
              <dd>{statuses[user.status] || '상태 확인 필요'}</dd>
            </div>
            <div>
              <dt>가입 일시</dt>
              <dd>
                {new Date(user.created_at).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })}
              </dd>
            </div>
          </dl>
          <p className="last-updated">
            회원 정보 확인 {updatedAt ? new Date(updatedAt).toLocaleString('ko-KR') : '—'}
          </p>
        </section>
        <section className="panel" aria-busy={loading}>
          <div className="panel-heading">
            <h2>내 계좌 현황</h2>
            <Link to="/accounts">계좌 관리 →</Link>
          </div>
          {error && (
            <div className="notice error" role="alert">
              {error}{' '}
              <button
                className="button button-secondary"
                disabled={loading}
                onClick={() => setReload((value) => value + 1)}
              >
                다시 조회
              </button>
            </div>
          )}
          {loading && <p role="status">계좌 현황을 확인하고 있어요.</p>}
          {accounts && (
            <>
              <p className="summary-label">현재 총 잔액</p>
              <strong className="profile-total">{formatWon(String(total))}</strong>
              <dl className="profile-details">
                <div>
                  <dt>보유 계좌</dt>
                  <dd>{accounts.length}개</dd>
                </div>
                <div>
                  <dt>정상 계좌</dt>
                  <dd>{count('ACTIVE')}개</dd>
                </div>
                <div>
                  <dt>거래 정지 계좌</dt>
                  <dd>{count('FROZEN')}개</dd>
                </div>
                <div>
                  <dt>해지 계좌</dt>
                  <dd>{count('CLOSED')}개</dd>
                </div>
              </dl>
              {accounts.length === 0 && (
                <Link className="button button-primary" to="/accounts/new">
                  첫 계좌 만들기
                </Link>
              )}
              <p className="last-updated">
                계좌 정보 확인{' '}
                {accountsUpdatedAt ? new Date(accountsUpdatedAt).toLocaleString('ko-KR') : '—'}
              </p>
            </>
          )}
        </section>
      </div>
      <section className="panel spending-panel">
        <div className="panel-heading">
          <h2>로그인 관리</h2>
          <span className="badge">로그인 중</span>
        </div>
        <p>
          화면 상단에서 자동 로그아웃까지 남은 시간을 확인하고 로그인 시간을 연장할 수 있습니다.
        </p>
        <p>공용 기기에서는 사용을 마친 뒤 로그아웃해 주세요.</p>
        <button
          className="button button-secondary"
          disabled={signingOut}
          onClick={() => void store.logout()}
        >
          {signingOut ? '로그아웃 중...' : '이 브라우저에서 로그아웃'}
        </button>
      </section>
    </AppShell>
  );
}
