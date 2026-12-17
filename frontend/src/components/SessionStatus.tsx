import { useEffect, useState } from 'react';
import { useAuth } from '../app/AuthProvider.tsx';
import { Icon } from './Icon.tsx';

export function SessionStatus() {
  const { store, user } = useAuth();
  const [now, setNow] = useState(Date.now());
  const [pending, setPending] = useState(false);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  if (!user) return null;
  const seconds = Math.max(0, Math.ceil((store.getIdleDeadline() - now) / 1000));
  const time = `${Math.floor(seconds / 60)
    .toString()
    .padStart(2, '0')}:${(seconds % 60).toString().padStart(2, '0')}`;
  return (
    <div className={`session-status ${seconds <= 60 ? 'session-warning' : ''}`}>
      <span>
        <Icon name="clock" size={16} />
        자동 로그아웃 <strong>{time}</strong>
      </span>
      {seconds <= 60 && <span role="status">잠시 후 로그아웃됩니다.</span>}
      <button
        type="button"
        disabled={pending}
        onClick={() => {
          setPending(true);
          void store.keepAlive().finally(() => setPending(false));
        }}
      >
        {pending ? '확인 중' : '시간 연장'}
      </button>
    </div>
  );
}
