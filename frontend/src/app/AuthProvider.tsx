import { createContext, useContext, useEffect, useState, useSyncExternalStore } from 'react';
import type { ReactNode } from 'react';
import { AuthStore } from './auth-store.ts';

const AuthContext = createContext<AuthStore | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [store] = useState(() => new AuthStore());
  useEffect(() => {
    void store.restore();
    const channel =
      typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('flow-session') : null;
    let lastSent = 0;
    let previousUser = store.getSnapshot().user;
    const unsubscribe = store.subscribe(() => {
      const user = store.getSnapshot().user;
      if (previousUser && !user && store.getSnapshot().broadcastLogout)
        channel?.postMessage('logout');
      previousUser = user;
    });
    if (channel)
      channel.onmessage = (event: MessageEvent<unknown>) => {
        if (event.data === 'activity') store.activity();
        if (event.data === 'logout') store.acceptRemoteLogout();
      };
    const activity = () => {
      store.activity();
      if (store.getSnapshot().user && Date.now() - lastSent > 1000) {
        channel?.postMessage('activity');
        lastSent = Date.now();
      }
    };
    const visibility = () => {
      if (document.visibilityState === 'visible') store.checkExpiry();
    };
    window.addEventListener('pointerdown', activity, { passive: true });
    window.addEventListener('keydown', activity);
    window.addEventListener('scroll', activity, { passive: true });
    document.addEventListener('visibilitychange', visibility);
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') void store.maintain();
    }, 30_000);
    return () => {
      clearInterval(timer);
      unsubscribe();
      channel?.close();
      window.removeEventListener('pointerdown', activity);
      window.removeEventListener('keydown', activity);
      window.removeEventListener('scroll', activity);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [store]);
  return <AuthContext.Provider value={store}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const store = useContext(AuthContext);
  if (!store) throw new Error('AuthProvider is required');
  const snapshot = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  return { ...snapshot, store };
}
