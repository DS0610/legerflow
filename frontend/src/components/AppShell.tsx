import type { ReactNode } from 'react';
import { Link, NavLink } from 'react-router';
import { useAuth } from '../app/AuthProvider.tsx';
import { Brand, Icon } from './Icon.tsx';
import { SessionStatus } from './SessionStatus.tsx';

export function AppShell({
  children,
  title = '대시보드',
}: {
  children: ReactNode;
  title?: string;
}) {
  const { user, signingOut, refreshError, store } = useAuth();
  if (!user) return null;
  const initial = (user.email || 'F').slice(0, 1).toUpperCase();
  return (
    <div className="dashboard-layout">
      <aside className="sidebar">
        <Link to="/" className="brand-link" aria-label="FLOW 대시보드">
          <Brand />
        </Link>
        <div className="workspace-label">MY WORKSPACE</div>
        <nav aria-label="주 메뉴">
          <NavLink to="/" end className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}>
            <Icon name="grid" />
            대시보드
          </NavLink>
          <NavLink
            to="/accounts"
            className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          >
            <Icon name="wallet" />내 계좌
          </NavLink>
          <NavLink
            to="/transfers/new"
            className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          >
            <Icon name="wallet" />
            이체
          </NavLink>
          <NavLink
            to="/my-data"
            className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          >
            <Icon name="grid" />
            마이데이터
          </NavLink>
          <NavLink
            to="/spending-reports"
            className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          >
            <Icon name="report" />
            소비 리포트
          </NavLink>
          <NavLink
            to="/profile"
            className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          >
            <Icon name="user" />내 정보
          </NavLink>
          <NavLink to="/help" className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}>
            <Icon name="help" />
            이용안내
          </NavLink>
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-tip">
            <Icon name="shield" />
            <p>
              내 정보는 나답게,
              <br />
              나의 금융은 FLOW에서.
            </p>
          </div>
          <button
            className="nav-item logout"
            disabled={signingOut}
            onClick={() => {
              void store.logout();
            }}
          >
            <Icon name="logout" />
            {signingOut ? '로그아웃 중...' : '로그아웃'}
          </button>
        </div>
      </aside>
      <div className="dashboard-main">
        <header className="dashboard-header">
          <div>
            <span className="breadcrumb">
              나의 공간 <span>/</span> {title}
            </span>
            <div className="mobile-brand">
              <Brand />
            </div>
          </div>
          <div className="header-user">
            <span className="avatar small">{initial}</span>
            <span>{user.email || '회원'}</span>
            <button
              className="mobile-logout icon-button"
              aria-label="로그아웃"
              disabled={signingOut}
              onClick={() => store.logout()}
            >
              <Icon name="logout" />
            </button>
          </div>
        </header>
        <main className="dashboard-content" id="main-content">
          <SessionStatus />
          {refreshError && (
            <div role="alert" className="notice error">
              {refreshError}
            </div>
          )}
          {children}
          <footer className="dashboard-footer">
            <span>FLOW · 나의 금융, 한곳에서.</span>
            <span>© {new Date().getFullYear()} FLOW</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
