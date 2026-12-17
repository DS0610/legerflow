import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { accountsApi, ApiError, transfersApi } from '../api/client.ts';
import type { Account, TransferDraft, TransferOutcome } from '../api/client.ts';
import { useAuth } from '../app/AuthProvider.tsx';
import { AppShell } from '../components/AppShell.tsx';
import { formatWon } from '../features/accounts/opening-key.ts';
import {
  beginTransfer,
  clearTransfer,
  finishTransfer,
  pendingTransferKey,
} from '../features/transfers/request-key.ts';

const accountName = (account: Account) =>
  account.display_name || `나의 통장 · ${account.account_number.slice(-4)}`;
const rejectionMessages: Record<string, string> = {
  INSUFFICIENT_BALANCE: '출금 통장의 잔액이 부족해 이체하지 않았습니다.',
  ACCOUNT_NOT_FOUND: '본인 소유의 출금·입금 통장을 확인할 수 없어 이체하지 않았습니다.',
  ACCOUNT_UNAVAILABLE: '정상 이용 중인 원화 통장끼리만 이체할 수 있습니다.',
  BALANCE_LIMIT_EXCEEDED: '계좌 잔액 한도를 초과해 이체하지 않았습니다.',
  SAME_ACCOUNT: '서로 다른 통장을 선택해 주세요. 이체하지 않았습니다.',
};
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : '이체 결과를 확인하지 못했습니다.';

export function TransfersPage() {
  const { user, store } = useAuth();
  const [params] = useSearchParams();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [sourceId, setSourceId] = useState(params.get('source') || '');
  const [destination, setDestination] = useState('');
  const [amount, setAmount] = useState('');
  const [draft, setDraft] = useState<TransferDraft | null>(null);
  const [phase, setPhase] = useState<'input' | 'confirm' | 'pending' | 'result'>('input');
  const [key, setKey] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<TransferOutcome | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [storageError, setStorageError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [accountError, setAccountError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const [reload, setReload] = useState(0);
  const submitting = useRef(false);
  const alive = useRef(true);

  useEffect(() => {
    document.title = '이체 · FLOW';
    let cancelled = false;
    alive.current = true;
    setLoading(true);
    setError('');
    setAccountError(false);
    const load = async () => {
      if (!user) return;
      try {
        const pending = pendingTransferKey(sessionStorage, user.id);
        if (!cancelled) setStorageError(false);
        if (pending && !cancelled) {
          setKey(pending);
          setPhase('pending');
          try {
            const result = await store.authorized((token) => transfersApi.result(token, pending));
            if (!cancelled) {
              accept(result, pending, true);
            }
          } catch (err) {
            if (!cancelled) {
              setMissing(err instanceof ApiError && err.status === 404);
              setError(
                err instanceof ApiError && err.status === 404
                  ? '아직 저장된 결과가 없습니다. 진행 중일 수 있으므로 결과를 다시 확인해 주세요.'
                  : errorText(err),
              );
            }
          }
        }
      } catch {
        if (!cancelled) {
          setStorageError(true);
          setError(
            '이체 요청을 확인할 수 없습니다. 브라우저 저장소 사용을 허용한 뒤 다시 확인해 주세요.',
          );
        }
      }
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
        }
      } catch (err) {
        if (!cancelled) {
          setAccountError(true);
          setError(errorText(err));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
      alive.current = false;
    };
  }, [user, store, reload]);

  const source = accounts.find((account) => account.id === sourceId);
  const target = accounts.find((account) => account.account_number === destination);
  const activeAccounts = accounts.filter((account) => account.status === 'ACTIVE');

  function review() {
    setError('');
    if (
      storageError ||
      !source ||
      !target ||
      source.id === target.id ||
      source.status !== 'ACTIVE' ||
      target.status !== 'ACTIVE'
    ) {
      setError('서로 다른 본인 소유의 정상 통장을 선택해 주세요.');
      return;
    }
    if (!/^[1-9][0-9]{0,19}$/.test(amount)) {
      setError('이체 금액은 1원 이상의 정수로 입력해 주세요.');
      return;
    }
    if (BigInt(amount) > BigInt(source.balance)) {
      setError('출금 통장 잔액보다 큰 금액은 이체할 수 없습니다.');
      return;
    }
    setDraft({ source_id: source.id, destination_account_number: target.account_number, amount });
    setPhase('confirm');
  }

  function accept(result: TransferOutcome, confirmedKey: string, reset = false) {
    if (result.body.operation !== 'TRANSFER' || ![201, 404, 409, 422].includes(result.status))
      throw new Error('이체 결과를 확정하지 못했습니다. 다시 확인해 주세요.');
    if (!alive.current || !user) return;
    setOutcome(result);
    setPhase('result');
    setError('');
    try {
      finishTransfer(sessionStorage, user.id, confirmedKey, result);
      if (reset) {
        setNotice(
          result.status === 201
            ? `이전 이체 ${formatWon(result.body.amount)}이 완료되었습니다. 거래 내역에서 확인할 수 있습니다.`
            : rejectionMessages[result.body.code] || '이전 이체가 거절되었습니다.',
        );
        setKey(null);
        setDraft(null);
        setOutcome(null);
        setSourceId(params.get('source') || '');
        setDestination('');
        setAmount('');
        setPhase('input');
      }
    } catch {
      setError(
        '이체 결과는 확인했지만 요청 정보를 정리하지 못했습니다. 새 이체 전에 다시 확인해 주세요.',
      );
    }
  }

  async function recover() {
    if (!key || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    setMissing(false);
    try {
      accept(await store.authorized((token) => transfersApi.result(token, key)), key);
    } catch (err) {
      if (alive.current) {
        setMissing(err instanceof ApiError && err.status === 404);
        setError(
          err instanceof ApiError && err.status === 404
            ? '아직 저장된 결과가 없습니다. 진행 중일 수 있으므로 이체 실패로 확정하지 마세요. 같은 요청의 결과를 다시 확인할 수 있습니다.'
            : errorText(err),
        );
      }
    } finally {
      submitting.current = false;
      if (alive.current) setBusy(false);
    }
  }

  async function send() {
    if (!draft || !user || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    setMissing(false);
    let requestKey: string | null = null;
    try {
      try {
        requestKey = beginTransfer(sessionStorage, user.id, key || undefined);
      } catch {
        throw new Error(
          '이체 요청을 보관하지 못했습니다. 브라우저 저장소 사용을 허용한 뒤 다시 시도해 주세요.',
        );
      }
      setKey(requestKey);
      setPhase('pending');
      const receipt = await store.authorized((token) =>
        transfersApi.submit(token, draft, requestKey!),
      );
      accept({ status: 201, body: receipt }, requestKey);
    } catch (err) {
      if (!alive.current) return;
      setError(errorText(err));
      if (requestKey) {
        try {
          accept(
            await store.authorized((token) => transfersApi.result(token, requestKey!)),
            requestKey,
          );
        } catch (lookupError) {
          if (alive.current)
            setMissing(lookupError instanceof ApiError && lookupError.status === 404);
        }
      }
    } finally {
      submitting.current = false;
      if (alive.current) setBusy(false);
    }
  }

  function newTransfer() {
    if (!user || !key || !outcome) return;
    try {
      clearTransfer(sessionStorage, user.id, key);
    } catch (err) {
      setError(errorText(err));
      return;
    }
    setKey(null);
    setOutcome(null);
    setDraft(null);
    setAmount('');
    setDestination('');
    setPhase('input');
    setError('');
    setNotice('');
    setReload((value) => value + 1);
  }

  return (
    <AppShell title="이체">
      <div className="page-heading">
        <div>
          <span className="eyebrow">MOVE MY MONEY</span>
          <h1>이체</h1>
          <p>내 계좌 사이에서 필요한 만큼 옮겨보세요.</p>
        </div>
      </div>
      <section className="panel transfer-panel" aria-busy={loading || busy}>
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
        {loading && <p role="status">계좌와 진행 중인 이체를 확인하고 있어요.</p>}
        {!loading && (storageError || accountError) && (
          <button
            className="button button-secondary"
            onClick={() => setReload((value) => value + 1)}
          >
            다시 확인
          </button>
        )}
        {!loading && !storageError && !accountError && phase === 'input' && (
          <>
            {key && (
              <p className="notice">
                결과가 확인되지 않은 이전 요청입니다. 이전과 같은 통장·금액을 입력해 주세요. 요청
                번호는 유지합니다.
              </p>
            )}
            {activeAccounts.length < 2 ? (
              <>
                <h2>정상 이용 중인 통장이 두 개 필요해요</h2>
                <p>입금받을 내 통장을 개설한 뒤 이용해 주세요.</p>
                <Link className="button button-primary" to="/accounts/new">
                  계좌 개설
                </Link>
              </>
            ) : (
              <form
                className="transfer-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  review();
                }}
              >
                <label>
                  출금 통장
                  <select
                    required
                    value={sourceId}
                    onChange={(event) => {
                      setSourceId(event.target.value);
                      if (
                        accounts.find((a) => a.id === event.target.value)?.account_number ===
                        destination
                      )
                        setDestination('');
                    }}
                  >
                    <option value="">출금 통장을 선택하세요</option>
                    {activeAccounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {accountName(account)} · {account.account_number}
                      </option>
                    ))}
                  </select>
                </label>
                {source && <p className="subtle-label">조회한 잔액 {formatWon(source.balance)}</p>}
                <label>
                  입금 통장 (내 계좌)
                  <select
                    required
                    value={destination}
                    onChange={(event) => setDestination(event.target.value)}
                  >
                    <option value="">입금 통장을 선택하세요</option>
                    {activeAccounts
                      .filter((a) => a.id !== sourceId)
                      .map((account) => (
                        <option key={account.id} value={account.account_number}>
                          {accountName(account)} · {account.account_number}
                        </option>
                      ))}
                  </select>
                </label>
                <label>
                  이체 금액 (원)
                  <input
                    required
                    inputMode="numeric"
                    pattern="[1-9][0-9]*"
                    maxLength={20}
                    placeholder="예) 10000"
                    value={amount}
                    onChange={(event) => setAmount(event.target.value)}
                  />
                </label>
                <button className="button button-primary">이체 내용 확인</button>
              </form>
            )}
          </>
        )}
        {!loading && phase === 'confirm' && draft && (
          <>
            <h2>이 내용으로 이체할까요?</h2>
            <TransferSummary draft={draft} accounts={accounts} />
            <div className="account-actions">
              <button
                className="button button-secondary"
                disabled={busy}
                onClick={() => {
                  setPhase('input');
                  setError('');
                }}
              >
                내용 수정
              </button>
              <button className="button button-primary" disabled={busy} onClick={() => void send()}>
                {formatWon(draft.amount)} 이체하기
              </button>
            </div>
          </>
        )}
        {!loading && phase === 'pending' && (
          <>
            <h2>{busy ? '이체 결과를 확인하고 있어요' : '이체 결과 확인이 필요해요'}</h2>
            {draft && <TransferSummary draft={draft} accounts={accounts} />}
            <p>응답이 없더라도 이체가 완료되었을 수 있습니다. 먼저 결과를 확인해 주세요.</p>
            <div className="account-actions">
              <button
                className="button button-primary"
                disabled={busy}
                onClick={() => void recover()}
              >
                이체 결과 확인
              </button>
              {draft && (
                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={() => void send()}
                >
                  동일 내용으로 재시도
                </button>
              )}
              {missing && !draft && (
                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={() => {
                    setPhase('input');
                    setError('');
                  }}
                >
                  이전 내용 다시 입력
                </button>
              )}
            </div>
          </>
        )}
        {!loading && phase === 'result' && outcome && (
          <>
            <span className="badge">{outcome.status === 201 ? '이체 완료' : '이체 거절'}</span>
            {outcome.status === 201 ? (
              <>
                <h2>{formatWon(outcome.body.amount)}을 옮겼어요</h2>
                <dl className="profile-details">
                  <div>
                    <dt>출금 통장</dt>
                    <dd>
                      {outcome.body.source_name || '내 통장'} · {outcome.body.source_account_number}
                    </dd>
                  </div>
                  <div>
                    <dt>입금 통장</dt>
                    <dd>
                      {outcome.body.destination_name || '내 통장'} ·{' '}
                      {outcome.body.destination_account_number}
                    </dd>
                  </div>
                  <div>
                    <dt>출금 통장 이체 직후 잔액</dt>
                    <dd>{formatWon(outcome.body.source_balance)}</dd>
                  </div>
                  <div>
                    <dt>입금 통장 이체 직후 잔액</dt>
                    <dd>{formatWon(outcome.body.destination_balance)}</dd>
                  </div>
                </dl>
                <div className="account-actions">
                  <Link
                    className="button button-secondary"
                    to={`/accounts/${outcome.body.source_id}`}
                  >
                    출금 통장 내역
                  </Link>
                  <Link
                    className="button button-secondary"
                    to={`/accounts/${outcome.body.destination_id}`}
                  >
                    입금 통장 내역
                  </Link>
                </div>
              </>
            ) : (
              <p role="status">
                {rejectionMessages[outcome.body.code] ||
                  '이체가 거절되었습니다. 계좌와 금액을 확인해 주세요.'}
              </p>
            )}
            <div className="account-actions">
              <button className="button button-primary" onClick={newTransfer}>
                새 이체
              </button>
              <Link className="button button-secondary" to="/accounts">
                내 계좌 보기
              </Link>
            </div>
          </>
        )}
      </section>
    </AppShell>
  );
}

function TransferSummary({ draft, accounts }: { draft: TransferDraft; accounts: Account[] }) {
  const source = accounts.find((account) => account.id === draft.source_id);
  const destination = accounts.find(
    (account) => account.account_number === draft.destination_account_number,
  );
  return (
    <dl className="profile-details">
      <div>
        <dt>출금 통장</dt>
        <dd>{source ? `${accountName(source)} · ${source.account_number}` : '계좌 확인 필요'}</dd>
      </div>
      <div>
        <dt>입금 통장</dt>
        <dd>
          {destination
            ? `${accountName(destination)} · ${destination.account_number}`
            : draft.destination_account_number}
        </dd>
      </div>
      <div>
        <dt>이체 금액</dt>
        <dd>{formatWon(draft.amount)}</dd>
      </div>
    </dl>
  );
}
