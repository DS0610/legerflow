import { useEffect, useRef, useState } from 'react';
import { ApiError, ledgerApi } from '../../api/client.ts';
import { useAuth } from '../../app/AuthProvider.tsx';
import { formatWon } from '../accounts/opening-key.ts';
import { TransactionHistory } from '../transactions/TransactionHistory.tsx';

export function AccountActivity({ accountId, reload }: { accountId: string; reload: number }) {
  return <TransactionHistory accountId={accountId} reload={reload} />;
}

export function DevelopmentFunding({
  accountId,
  onComplete,
}: {
  accountId: string;
  onComplete: () => void;
}) {
  const { user, store } = useAuth();
  const [enabled, setEnabled] = useState(false);
  const [amount, setAmount] = useState('');
  const [pending, setPending] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const submitting = useRef(false);
  const alive = useRef(true);
  const storageName = `flow-funding:${user?.id}:${accountId}`;
  useEffect(() => {
    let cancelled = false;
    alive.current = true;
    void store
      .authorized((token) => ledgerApi.capabilities(token))
      .then((result) => {
        if (!cancelled) setEnabled(result.development_funding);
      })
      .catch(() => {
        /* Funding remains hidden until server confirms availability. */
      });
    try {
      setPending(Boolean(sessionStorage.getItem(storageName)));
    } catch {
      /* Submit reports storage failure. */
    }
    return () => {
      cancelled = true;
      alive.current = false;
    };
  }, [store, storageName]);
  function complete(key: string, value: string) {
    try {
      if (sessionStorage.getItem(storageName) === key) sessionStorage.removeItem(storageName);
    } catch {
      /* Recovery can confirm this result again. */
    }
    if (!alive.current) return;
    setPending(false);
    setSuccess(`${formatWon(value)} 가상 충전이 완료되었습니다.`);
    onComplete();
  }
  async function submit(recover = false) {
    if (!user || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    setSuccess('');
    try {
      let key: string;
      try {
        const existing = sessionStorage.getItem(storageName);
        if (recover && !existing) throw new Error('진행 중인 요청이 없습니다.');
        key = existing || crypto.randomUUID();
        if (!existing) sessionStorage.setItem(storageName, key);
        setPending(true);
      } catch {
        throw new Error('요청을 보관할 수 없습니다. 브라우저 저장소 사용을 허용해 주세요.');
      }
      if (recover) {
        const result = await store.authorized((token) => ledgerApi.fundingResult(token, key));
        if (result.status === 201 && result.body.account_id === accountId)
          complete(key, result.body.amount);
        else if (result.status >= 400 && result.status < 500) {
          sessionStorage.removeItem(storageName);
          if (alive.current) {
            setPending(false);
            setError(
              '이전 충전 요청이 거절되었습니다. 금액과 계좌 상태를 확인한 뒤 새 요청을 제출하세요.',
            );
          }
        } else
          throw new Error('결과를 확정하지 못했습니다. 같은 요청의 결과를 다시 확인해 주세요.');
      } else {
        if (!/^[1-9][0-9]{0,7}$/.test(amount) || BigInt(amount) > 10000000n)
          throw new Error('1원부터 1,000만 원까지 정수로 입력해 주세요.');
        const result = await store.authorized((token) =>
          ledgerApi.fund(token, accountId, amount, key),
        );
        complete(key, result.amount);
      }
    } catch (err) {
      if (alive.current)
        setError(
          err instanceof ApiError && err.status === 404 && recover
            ? '아직 저장된 결과가 없습니다. 미처리 확정은 아니므로 이전과 같은 금액으로 재시도해 주세요.'
            : err instanceof Error
              ? err.message
              : '충전 결과를 확인하지 못했습니다.',
        );
    } finally {
      submitting.current = false;
      if (alive.current) setBusy(false);
    }
  }
  if (!enabled) return null;
  return (
    <section className="panel spending-panel">
      <span className="badge">개발 전용 · 가상 자금</span>
      <h2>테스트 자금 충전</h2>
      <p>실제 입금 없이 원장과 잔액을 확인하는 기능입니다. 한 번에 최대 1,000만 원을 충전합니다.</p>
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {success && (
        <p className="notice" role="status">
          {success}
        </p>
      )}
      {pending && (
        <p className="notice">
          진행 중인 요청이 있습니다. 결과를 먼저 확인하세요. 재시도할 때는 이전과 같은 금액을
          입력하세요.
        </p>
      )}
      <form
        className="funding-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <label>
          충전 금액 (원)
          <input
            aria-label="충전 금액"
            placeholder="예) 10000"
            inputMode="numeric"
            pattern="[1-9][0-9]*"
            required
            maxLength={8}
            value={amount}
            disabled={busy}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <button className="button button-primary" disabled={busy}>
          {busy ? '확인 중...' : pending ? '같은 요청으로 재시도' : '가상 자금 충전'}
        </button>
        {pending && (
          <button
            type="button"
            className="button button-secondary"
            disabled={busy}
            onClick={() => void submit(true)}
          >
            충전 결과 확인
          </button>
        )}
      </form>
    </section>
  );
}
