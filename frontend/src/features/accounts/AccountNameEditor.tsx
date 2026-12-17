import { useEffect, useRef, useState } from 'react';
import { accountsApi } from '../../api/client.ts';
import type { Account } from '../../api/client.ts';
import { useAuth } from '../../app/AuthProvider.tsx';

export function AccountNameEditor({
  account,
  onSaved,
}: {
  account: Account;
  onSaved: (account: Account) => void;
}) {
  const { store } = useAuth();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(account.display_name || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const submitting = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  async function save() {
    if (submitting.current) return;
    const value = name.trim();
    if (!value || Array.from(value).length > 60) {
      setError('계좌명은 공백을 제외하고 1~60자로 입력해 주세요.');
      return;
    }
    submitting.current = true;
    setBusy(true);
    setError('');
    setSaved(false);
    try {
      const result = await store.authorized((token) =>
        accountsApi.rename(token, account.id, value),
      );
      if (!alive.current) return;
      onSaved(result);
      setName(result.display_name || '');
      setEditing(false);
      setSaved(true);
    } catch (err) {
      if (alive.current)
        setError(
          err instanceof Error ? err.message : '계좌명을 저장하지 못했습니다. 다시 시도해 주세요.',
        );
    } finally {
      submitting.current = false;
      if (alive.current) setBusy(false);
    }
  }

  return (
    <div className="account-name-editor">
      <h2>{account.display_name || `나의 통장 · ${account.account_number.slice(-4)}`}</h2>
      {!editing ? (
        <>
          <button
            className="button button-secondary account-action-small"
            onClick={() => {
              setName(account.display_name || '');
              setError('');
              setSaved(false);
              setEditing(true);
            }}
          >
            계좌명 변경
          </button>
          {saved && <p role="status">계좌명을 저장했습니다.</p>}
        </>
      ) : (
        <form
          className="funding-form"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <label>
            계좌명
            <input
              aria-label="계좌명"
              value={name}
              maxLength={60}
              required
              disabled={busy}
              autoFocus
              onChange={(event) => setName(event.target.value)}
              aria-describedby="account-name-help"
            />
          </label>
          <button className="button button-primary" disabled={busy}>
            {busy ? '저장 중...' : '저장'}
          </button>
          <button
            className="button button-secondary"
            type="button"
            disabled={busy}
            onClick={() => {
              setEditing(false);
              setError('');
            }}
          >
            취소
          </button>
          <small id="account-name-help">최대 60자 · 예: 월급 통장, 여행 적금</small>
        </form>
      )}
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
