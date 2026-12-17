import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router';
import { accountsApi, ApiError } from '../api/client.ts';
import type { Account } from '../api/client.ts';
import { useAuth } from '../app/AuthProvider.tsx';
import { AppShell } from '../components/AppShell.tsx';
import { Icon } from '../components/Icon.tsx';
import { AccountNameEditor } from '../features/accounts/AccountNameEditor.tsx';
import { AccountActivity, DevelopmentFunding } from '../features/ledger/AccountActivity.tsx';
import { clearOpeningKey, formatWon, openingKey } from '../features/accounts/opening-key.ts';

const statuses = { ACTIVE: '정상', FROZEN: '거래 정지', CLOSED: '해지' };
const message = (error: unknown) =>
  error instanceof Error ? error.message : '정보를 불러오지 못했습니다.';

export function AccountsOverview() {
  const { store } = useAuth();
  const [items, setItems] = useState<Account[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const alive = useRef(false);
  const loading = useRef(false);
  useEffect(() => {
    let cancelled = false;
    alive.current = true;
    loading.current = true;
    setBusy(true);
    setError('');
    void store
      .authorized((token) => accountsApi.list(token))
      .then((result) => {
        if (!cancelled) {
          setItems(result.items);
          setCursor(result.next_cursor);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(message(err));
      })
      .finally(() => {
        if (!cancelled) {
          setBusy(false);
          loading.current = false;
        }
      });
    return () => {
      cancelled = true;
      alive.current = false;
    };
  }, [store, reload]);
  async function loadMore() {
    if (!cursor || loading.current) return;
    loading.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await store.authorized((token) => accountsApi.list(token, cursor));
      if (alive.current) {
        setItems((previous) => [
          ...previous,
          ...result.items.filter((item) => !previous.some((old) => old.id === item.id)),
        ]);
        setCursor(result.next_cursor);
      }
    } catch (err) {
      if (alive.current) setError(message(err));
    } finally {
      if (alive.current) {
        setBusy(false);
        loading.current = false;
      }
    }
  }
  return (
    <section className="panel accounts-panel" aria-busy={busy}>
      <div className="panel-heading">
        <h2>내 계좌</h2>
        <Link className="button button-primary" to="/accounts/new">
          계좌 개설
        </Link>
      </div>
      {error && (
        <div role="alert" className="notice error">
          {error}{' '}
          <button
            className="button button-secondary"
            disabled={busy}
            onClick={() => setReload((v) => v + 1)}
          >
            다시 조회
          </button>
        </div>
      )}
      {busy && <p role="status">계좌를 확인하고 있어요.</p>}
      {!busy && !error && items.length === 0 && (
        <div className="account-empty">
          <Icon name="wallet" size={40} />
          <h3>첫 계좌를 만들어 보세요</h3>
          <p>원화 계좌를 개설하고 잔액을 확인할 수 있어요.</p>
        </div>
      )}
      <div className="account-grid">
        {items.map((account) => (
          <Link className="account-card" to={`/accounts/${account.id}`} key={account.id}>
            <span>
              {account.display_name || `나의 통장 · ${account.account_number.slice(-4)}`}{' '}
              <span className="badge">{statuses[account.status]}</span>
            </span>
            <small>계좌번호 · {account.account_number}</small>
            <strong>{formatWon(account.balance)}</strong>
            <span className="account-card-link">계좌 상세 보기 →</span>
          </Link>
        ))}
      </div>
      {cursor && (
        <button className="button button-secondary" disabled={busy} onClick={() => void loadMore()}>
          계좌 더 보기
        </button>
      )}
    </section>
  );
}

export function AccountsPage() {
  useEffect(() => {
    document.title = '내 계좌 · FLOW';
  }, []);
  return (
    <AppShell title="내 계좌">
      <div className="page-heading">
        <div>
          <span className="eyebrow">MY ACCOUNTS</span>
          <h1>나의 계좌</h1>
          <p>내 계좌의 잔액과 상태를 확인하세요.</p>
        </div>
      </div>
      <AccountsOverview />
    </AppShell>
  );
}

export function OpenAccountPage() {
  const { user, store } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    document.title = '계좌 개설 · FLOW';
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  async function open() {
    if (!user || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      let key: string;
      try {
        key = openingKey(sessionStorage, user.id);
      } catch {
        throw new Error(
          '개설 요청을 보관할 수 없습니다. 브라우저 저장소 사용을 허용한 뒤 다시 시도해 주세요.',
        );
      }
      const account = await store.authorized((token) => accountsApi.open(token, key));
      if (!alive.current) return;
      // Storage failure after confirmed success must not hide the created account.
      try {
        clearOpeningKey(sessionStorage, user.id, key);
      } catch {
        /* Retry stays safe. */
      }
      navigate(`/accounts/${account.id}`, { replace: true, state: { opened: true } });
    } catch (err) {
      if (alive.current) setError(message(err));
    } finally {
      if (alive.current) {
        submitting.current = false;
        setBusy(false);
      }
    }
  }
  return (
    <AppShell title="계좌 개설">
      <div className="page-heading">
        <div>
          <span className="eyebrow">NEW ACCOUNT</span>
          <h1>새로운 금융의 시작</h1>
          <p>내 이름으로 원화 계좌를 개설하세요.</p>
        </div>
      </div>
      <section className="panel account-opening">
        <Icon name="wallet" size={40} />
        <h2>FLOW 원화 계좌</h2>
        <p>계좌를 개설하면 잔액과 계좌 상태를 확인할 수 있어요.</p>
        <dl className="profile-details">
          <div>
            <dt>계정</dt>
            <dd>{user?.email}</dd>
          </div>
          <div>
            <dt>통화</dt>
            <dd>대한민국 원 · KRW</dd>
          </div>
          <div>
            <dt>초기 잔액</dt>
            <dd>0원</dd>
          </div>
        </dl>
        {error && (
          <div className="notice error" role="alert">
            {error}
            <p>
              응답을 확인하지 못했다면 같은 버튼으로 다시 시도하세요. 같은 개설 요청은 한 번만
              처리됩니다.
            </p>
          </div>
        )}
        <div className="account-actions">
          <button className="button button-primary" disabled={busy} onClick={() => void open()}>
            {busy ? '개설 확인 중...' : error ? '같은 요청으로 다시 시도' : '계좌 개설하기'}
          </button>
          <Link className="button button-secondary" to="/accounts">
            내 계좌 보기
          </Link>
        </div>
      </section>
    </AppShell>
  );
}

export function AccountDetailPage() {
  const { id = '' } = useParams();
  const { store } = useAuth();
  const location = useLocation();
  const [account, setAccount] = useState<Account | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let cancelled = false;
    document.title = '계좌 상세 · FLOW';
    setBusy(true);
    setAccount(null);
    setError('');
    void store
      .authorized((token) => accountsApi.detail(token, id))
      .then((result) => {
        if (!cancelled) setAccount(result);
      })
      .catch((err: unknown) => {
        if (!cancelled)
          setError(
            err instanceof ApiError && err.status === 404
              ? '계좌를 찾을 수 없습니다. 내 계좌 목록을 확인해 주세요.'
              : message(err),
          );
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id, store, reload]);
  const current = account?.id === id ? account : null;
  return (
    <AppShell title="계좌 상세">
      <div className="page-heading">
        <div>
          <span className="eyebrow">ACCOUNT DETAILS</span>
          <h1>내 계좌 상세</h1>
          <p>잔액과 계좌 정보를 확인하세요.</p>
        </div>
        <Link to="/accounts" className="button button-secondary">
          계좌 목록
        </Link>
      </div>
      {location.state?.opened && (
        <p className="notice" role="status">
          계좌 개설이 완료되었습니다.
        </p>
      )}
      <section className="panel account-detail" aria-busy={busy}>
        {busy && <p role="status">계좌 정보를 확인하고 있어요.</p>}
        {error && (
          <div className="notice error" role="alert">
            {error}{' '}
            <button className="button button-secondary" onClick={() => setReload((v) => v + 1)}>
              다시 조회
            </button>
          </div>
        )}
        {current && (
          <>
            <div className="panel-heading account-detail-heading">
              <AccountNameEditor key={current.id} account={current} onSaved={setAccount} />
              <span className="badge">{statuses[current.status]}</span>
            </div>
            <p className="summary-label">현재 잔액</p>
            <strong className="account-balance">{formatWon(current.balance)}</strong>
            {current.status === 'ACTIVE' && (
              <Link
                className="button button-primary account-action-small account-transfer-button"
                to={`/transfers/new?source=${current.id}`}
              >
                이체하기
              </Link>
            )}
            <dl className="profile-details">
              <div>
                <dt>계좌번호</dt>
                <dd className="account-id">{current.account_number}</dd>
              </div>
              <div>
                <dt>통화</dt>
                <dd>{current.currency}</dd>
              </div>
              <div>
                <dt>개설일</dt>
                <dd>{new Date(current.created_at).toLocaleString('ko-KR')}</dd>
              </div>
              <div>
                <dt>계좌 상태</dt>
                <dd>{statuses[current.status]}</dd>
              </div>
            </dl>
          </>
        )}
      </section>
      {!error && (
        <>
          <DevelopmentFunding key={id} accountId={id} onComplete={() => setReload((v) => v + 1)} />
          <AccountActivity key={`history:${id}`} accountId={id} reload={reload} />
        </>
      )}
    </AppShell>
  );
}
