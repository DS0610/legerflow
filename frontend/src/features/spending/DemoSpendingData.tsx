import { useEffect, useRef, useState } from 'react';
import { ledgerApi } from '../../api/client.ts';
import type { DemoSpendingResult } from '../../api/client.ts';
import { useAuth } from '../../app/AuthProvider.tsx';

export function DemoSpendingData({
  onCreated,
}: {
  onCreated: (result: DemoSpendingResult) => void;
}) {
  const { user, store } = useAuth();
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    let cancelled = false;
    alive.current = true;
    void store
      .authorized((token) => ledgerApi.capabilities(token))
      .then((result) => {
        if (!cancelled) setEnabled(result.development_demo_data);
      })
      .catch(() => {
        /* Only display the mutation when the server confirms development mode. */
      });
    return () => {
      cancelled = true;
      alive.current = false;
    };
  }, [store]);
  async function create() {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await store.authorized((token) => ledgerApi.seedSpending(token));
      if (alive.current) onCreated(result);
    } catch (err) {
      if (alive.current)
        setError(
          err instanceof Error
            ? err.message
            : '가상 소비 데이터를 생성하지 못했습니다. 다시 시도해 주세요.',
        );
    } finally {
      submitting.current = false;
      if (alive.current) setBusy(false);
    }
  }
  if (!enabled || user?.role !== 'CUSTOMER') return null;
  return (
    <section className="panel demo-spending-panel" aria-busy={busy}>
      <div>
        <span className="badge">개발 전용 · 더미 데이터</span>
        <h2>소비 데이터로 대시보드를 채워보세요</h2>
        <p>
          현재 로그인 계정에 샘플 통장 3개와 최근 완료된 6개월 및 이번 달 오늘까지의 급여·소비·저축
          내역을 생성합니다. 기존 통장과 잔액은 유지합니다.
        </p>
        <small>실제 결제 내역이 아닙니다. 다시 실행해도 같은 자료를 중복 생성하지 않습니다.</small>
      </div>
      <button
        type="button"
        className="button button-primary"
        disabled={busy}
        onClick={() => void create()}
      >
        {busy ? 'DB에 데이터 생성 중...' : '가상 소비 데이터 생성'}
      </button>
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
