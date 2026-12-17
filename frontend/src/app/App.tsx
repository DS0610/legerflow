import { Link, Navigate, Route, Routes } from 'react-router';
import { useAuth } from './AuthProvider.tsx';
import { HelpChatbot } from '../features/chatbot/HelpChatbot.tsx';
import { AuthPage } from '../pages/AuthPage.tsx';
import { TransfersPage } from '../pages/Transfers.tsx';
import { HelpPage } from '../pages/Help.tsx';
import { ProfilePage } from '../pages/Profile.tsx';
import { MyDataPage } from '../pages/MyData.tsx';
import { SpendingReportsPage } from '../pages/SpendingReports.tsx';
import { Dashboard } from '../pages/Dashboard.tsx';
import { AccountsPage, OpenAccountPage, AccountDetailPage } from '../pages/Accounts.tsx';

export function App() {
  const { user, restoring, restoreError, store } = useAuth();
  if (restoring)
    return (
      <main className="not-found" aria-busy="true">
        <h1>로그인 상태를 확인하고 있어요</h1>
        <p role="status">잠시만 기다려 주세요.</p>
      </main>
    );
  if (restoreError)
    return (
      <main className="not-found">
        <h1>연결을 확인해 주세요</h1>
        <p role="alert">{restoreError}</p>
        <button
          className="button button-primary"
          onClick={() => {
            void store.restore(true);
          }}
        >
          다시 확인
        </button>
      </main>
    );
  return (
    <>
      <a className="skip-link" href="#main-content">
        본문으로 이동
      </a>
      <Routes>
        <Route path="/login" element={<AuthPage key="login" mode="login" />} />
        <Route path="/register" element={<AuthPage key="register" mode="register" />} />
        <Route
          path="/"
          element={user ? <Dashboard key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/transfers/new"
          element={user ? <TransfersPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/help"
          element={user ? <HelpPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/profile"
          element={user ? <ProfilePage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/my-data"
          element={user ? <MyDataPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/spending-reports"
          element={user ? <SpendingReportsPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/spending-reports/:id"
          element={user ? <SpendingReportsPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/accounts"
          element={user ? <AccountsPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/accounts/new"
          element={user ? <OpenAccountPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/accounts/:id"
          element={user ? <AccountDetailPage key={user.id} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="*"
          element={
            <main className="not-found">
              <span className="eyebrow">404</span>
              <h1>페이지를 찾을 수 없어요</h1>
              <p>주소를 확인하거나 시작 화면으로 돌아가 주세요.</p>
              <Link className="button button-primary" to={user ? '/' : '/login'}>
                시작 화면으로
              </Link>
            </main>
          }
        />
      </Routes>
      {user && <HelpChatbot key={user.id} />}
    </>
  );
}
