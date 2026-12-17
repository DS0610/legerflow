import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router';
import { api, ApiError } from '../api/client.ts';
import { useAuth } from '../app/AuthProvider.tsx';
import { Brand, Icon } from '../components/Icon.tsx';

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const register = mode === 'register';
  const { user, notice, store } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const routeState = location.state as { email?: string; registered?: boolean } | null;
  const [email, setEmail] = useState(routeState?.email || '');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [visible, setVisible] = useState(false);
  const [confirmVisible, setConfirmVisible] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errorRef = useRef<HTMLDivElement>(null);
  const submitting = useRef(false);

  useEffect(() => {
    document.title = `${register ? '회원가입' : '로그인'} · FLOW`;
  }, [register]);
  useEffect(() => {
    if (error) errorRef.current?.focus();
  }, [error]);

  if (user) return <Navigate to="/" replace />;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    setError(null);
    if (register && password !== confirmation) {
      setError('비밀번호가 일치하지 않습니다. 다시 확인해 주세요.');
      return;
    }
    submitting.current = true;
    setPending(true);
    try {
      if (register) {
        await api.register({ email: email.trim(), password });
        setPassword('');
        setConfirmation('');
        navigate('/login', { replace: true, state: { email: email.trim(), registered: true } });
      } else {
        await store.login(email.trim(), password);
        setPassword('');
        navigate('/', { replace: true });
      }
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? register && caught.status === 0
            ? '가입 결과를 확인하지 못했습니다. 로그인 화면에서 가입 여부를 확인해 주세요.'
            : caught.message
          : '요청을 처리하지 못했습니다. 다시 시도해 주세요.',
      );
    } finally {
      submitting.current = false;
      setPending(false);
    }
  }

  return (
    <main className="auth-layout">
      <section className="auth-story" aria-label="FLOW 소개">
        <Link to="/login" className="brand-link" aria-label="FLOW 로그인">
          <Brand light />
        </Link>
        <div className="story-content">
          <span className="eyebrow light-eyebrow">YOUR EVERYDAY, IN FLOW</span>
          <h1>
            나의 금융을,
            <br />
            <em>더 명확하게.</em>
          </h1>
          <p>
            복잡함은 덜고, 나에게 집중하세요.
            <br />
            차근차근 시작하는 나만의 금융 관리.
          </p>
          <div className="flow-visual" aria-hidden="true">
            <div className="orbit orbit-one" />
            <div className="orbit orbit-two" />
            <div className="visual-card">
              <div className="visual-card-top">
                <Brand light />
                <span>MY SPACE</span>
              </div>
              <div className="visual-wave">
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
              </div>
              <div className="visual-card-bottom">
                <span>
                  Make room for
                  <br />
                  what matters.
                </span>
                <span className="card-mark">F</span>
              </div>
            </div>
            <div className="floating-chip">
              <span>
                <Icon name="check" size={18} />
              </span>
              가벼운 시작, 새로운 흐름
            </div>
          </div>
        </div>
        <div className="story-footer">
          <span>매일의 금융을 잇는 작은 시작.</span>
          <span>FLOW © {new Date().getFullYear()}</span>
        </div>
      </section>

      <section
        className="auth-main"
        id="main-content"
        tabIndex={-1}
        aria-label={register ? '회원가입' : '로그인'}
      >
        <div className="mobile-brand">
          <Brand />
        </div>
        <div className="auth-form-wrap">
          <div className="section-icon">
            <Icon name={register ? 'user' : 'lock'} size={24} />
          </div>
          <span className="eyebrow">{register ? 'A FRESH START' : 'WELCOME BACK'}</span>
          <h2>{register ? '새로운 흐름의 시작' : '다시 만나 반가워요'}</h2>
          <p className="auth-description">
            {register
              ? '이메일 하나로 나만의 금융 공간을 만들어 보세요.'
              : '로그인하고 나만의 금융 공간을 만나보세요.'}
          </p>
          <nav className="auth-tabs" aria-label="인증 메뉴">
            <Link to="/login" aria-current={!register ? 'page' : undefined}>
              로그인
            </Link>
            <Link to="/register" aria-current={register ? 'page' : undefined}>
              회원가입
            </Link>
          </nav>
          {!register && routeState?.registered && (
            <div className="notice success" role="status">
              <Icon name="check" />
              가입이 완료되었습니다. 이제 로그인해 주세요.
            </div>
          )}
          {!register && notice && (
            <div className="notice" role="status">
              {notice}
            </div>
          )}
          {error && (
            <div className="notice error" role="alert" tabIndex={-1} ref={errorRef}>
              {error}
            </div>
          )}
          <form
            onSubmit={(event) => {
              void submit(event);
            }}
            aria-busy={pending}
          >
            <fieldset disabled={pending}>
              <div className="field">
                <label htmlFor="email">이메일</label>
                <div className="input-wrap">
                  <Icon name="mail" />
                  <input
                    id="email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    placeholder="name@example.com"
                    maxLength={254}
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                  />
                </div>
              </div>
              <div className="field">
                <label htmlFor="password">비밀번호</label>
                <div className="input-wrap">
                  <Icon name="lock" />
                  <input
                    id="password"
                    name="password"
                    type={visible ? 'text' : 'password'}
                    autoComplete={register ? 'new-password' : 'current-password'}
                    placeholder={register ? '6자 이상 입력해 주세요' : '비밀번호를 입력해 주세요'}
                    minLength={register ? 6 : 1}
                    maxLength={128}
                    required
                    aria-describedby={register ? 'password-help' : undefined}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                  />
                  <button
                    type="button"
                    className="input-action"
                    aria-label={visible ? '비밀번호 숨기기' : '비밀번호 표시'}
                    aria-pressed={visible}
                    onClick={() => setVisible(!visible)}
                  >
                    <Icon name={visible ? 'eyeOff' : 'eye'} />
                  </button>
                </div>
                {register && <small id="password-help">비밀번호는 6~128자로 입력해 주세요.</small>}
              </div>
              {register && (
                <div className="field">
                  <label htmlFor="confirmation">비밀번호 확인</label>
                  <div className="input-wrap">
                    <Icon name="lock" />
                    <input
                      id="confirmation"
                      name="confirmation"
                      type={confirmVisible ? 'text' : 'password'}
                      autoComplete="new-password"
                      placeholder="비밀번호를 한 번 더 입력해 주세요"
                      minLength={6}
                      maxLength={128}
                      required
                      value={confirmation}
                      onChange={(event) => setConfirmation(event.target.value)}
                    />
                    <button
                      type="button"
                      className="input-action"
                      aria-label={confirmVisible ? '확인 비밀번호 숨기기' : '확인 비밀번호 표시'}
                      aria-pressed={confirmVisible}
                      onClick={() => setConfirmVisible(!confirmVisible)}
                    >
                      <Icon name={confirmVisible ? 'eyeOff' : 'eye'} />
                    </button>
                  </div>
                </div>
              )}
              <button type="submit" className="button button-primary full-width">
                {pending ? (
                  <>
                    <span className="spinner" />
                    {register ? '가입하는 중...' : '로그인하는 중...'}
                  </>
                ) : register ? (
                  '계정 만들기'
                ) : (
                  '로그인'
                )}
              </button>
            </fieldset>
          </form>
          {!register && (
            <div className="auth-assurance">
              <Icon name="shield" size={18} />
              <span>공용 기기에서는 이용 후 로그아웃해 주세요.</span>
            </div>
          )}
        </div>
        <footer className="auth-footer">일상의 금융, 자연스러운 흐름으로.</footer>
      </section>
    </main>
  );
}
