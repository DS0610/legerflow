import { api, ApiError } from '../api/client.ts';
import type { AuthApi, LoginResult, User } from '../api/client.ts';

export interface AuthSnapshot {
  user: User | null;
  notice: string | null;
  restoring: boolean;
  restoreError: string | null;
  refreshing: boolean;
  signingOut: boolean;
  refreshError: string | null;
  updatedAt: number | null;
  broadcastLogout: boolean;
}

function emptySnapshot(): AuthSnapshot {
  return {
    user: null,
    notice: null,
    restoring: false,
    restoreError: null,
    refreshing: false,
    signingOut: false,
    refreshError: null,
    updatedAt: null,
    broadcastLogout: false,
  };
}

export class AuthStore {
  private api: AuthApi;
  private token: string | null = null;
  private generation = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private listeners = new Set<() => void>();
  private snapshot: AuthSnapshot = { ...emptySnapshot(), restoring: true };
  private bootstrap: Promise<void> | null = null;
  private renewal: Promise<void> | null = null;
  private hasRestored = false;
  private lastActivity = 0;
  private lastRenewedActivity = 0;
  private idleSeconds = 1800;
  private absoluteDeadline = 0;
  private accessDeadline = 0;

  constructor(client: AuthApi = api) {
    this.api = client;
  }
  getSnapshot = (): AuthSnapshot => this.snapshot;
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  private publish(snapshot: AuthSnapshot): void {
    this.snapshot = snapshot;
    this.listeners.forEach((listener) => listener());
  }

  private validate(result: LoginResult): void {
    if (
      !result.access_token ||
      !Number.isFinite(result.expires_in) ||
      result.expires_in <= 0 ||
      result.expires_in > 3600 ||
      !Number.isFinite(result.idle_timeout_seconds) ||
      result.idle_timeout_seconds <= 0 ||
      !Number.isFinite(Date.parse(result.session_expires_at))
    ) {
      throw new ApiError(0, '로그인 응답을 확인하지 못했습니다. 다시 시도해 주세요.');
    }
  }

  getIdleDeadline = (): number =>
    Math.min(this.lastActivity + this.idleSeconds * 1000, this.absoluteDeadline);

  private scheduleExpiry(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(
      () => {
        this.checkExpiry();
      },
      Math.max(0, this.getIdleDeadline() - Date.now()),
    );
  }

  checkExpiry = (): boolean => {
    if (!this.snapshot.user) return false;
    if (Date.now() >= this.getIdleDeadline()) {
      this.clearLocal('로그인 시간이 만료되었습니다. 다시 로그인해 주세요.');
      // A background tab must not revoke another active tab's shared session.
      // The server independently rejects idle/absolute expiry on every request.
      return false;
    }
    return true;
  };

  activity = (): void => {
    if (!this.checkExpiry() || this.snapshot.signingOut) return;
    this.lastActivity = Date.now();
    this.scheduleExpiry();
  };

  private install(result: LoginResult, user: User): void {
    this.validate(result);
    this.token = result.access_token;
    this.accessDeadline = Date.now() + result.expires_in * 1000;
    this.idleSeconds = result.idle_timeout_seconds;
    this.absoluteDeadline = Date.parse(result.session_expires_at);
    this.lastActivity = Date.now();
    this.lastRenewedActivity = this.lastActivity;
    this.hasRestored = true;
    this.publish({ ...emptySnapshot(), user, updatedAt: Date.now() });
    this.scheduleExpiry();
    this.checkExpiry();
  }

  restore(force = false): Promise<void> {
    if (this.bootstrap) return this.bootstrap;
    if (this.hasRestored && !force) return Promise.resolve();
    const generation = this.generation;
    this.publish({ ...this.snapshot, restoring: true, restoreError: null });
    this.bootstrap = (async () => {
      try {
        const result = await this.api.refresh();
        this.validate(result);
        const user = await this.api.me(result.access_token);
        if (generation === this.generation) this.install(result, user);
      } catch (error) {
        if (generation !== this.generation) return;
        this.hasRestored = true;
        if (error instanceof ApiError && [401, 403].includes(error.status)) {
          this.clearLocal(null);
        } else {
          this.publish({
            ...this.snapshot,
            restoring: false,
            restoreError: '로그인 상태를 확인하지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.',
          });
        }
      } finally {
        this.bootstrap = null;
      }
    })();
    return this.bootstrap;
  }

  async login(email: string, password: string): Promise<void> {
    const generation = ++this.generation;
    const result = await this.api.login({ email, password });
    this.validate(result);
    const user = await this.api.me(result.access_token);
    if (generation === this.generation) this.install(result, user);
  }

  private clearLocal(notice: string | null, broadcastLogout = false): void {
    ++this.generation;
    clearTimeout(this.timer);
    this.token = null;
    this.hasRestored = true;
    this.publish({ ...emptySnapshot(), notice, broadcastLogout });
  }

  acceptRemoteLogout = (): void => {
    this.clearLocal('다른 창에서 로그아웃되었습니다.');
  };

  logout = async (notice: string | null = null): Promise<void> => {
    if (this.snapshot.signingOut) return;
    ++this.generation;
    this.publish({ ...this.snapshot, signingOut: true });
    try {
      await this.api.logout();
      this.clearLocal(notice, true);
    } catch {
      this.publish({
        ...this.snapshot,
        signingOut: false,
        refreshError: '서버에서 로그아웃을 완료하지 못했습니다. 연결을 확인하고 다시 눌러 주세요.',
      });
    }
  };

  maintain = (): Promise<void> => {
    if (
      !this.checkExpiry() ||
      this.snapshot.signingOut ||
      this.lastActivity <= this.lastRenewedActivity
    )
      return Promise.resolve();
    if (this.renewal) return this.renewal;
    const generation = this.generation;
    const activity = this.lastActivity;
    this.renewal = (async () => {
      try {
        const result = await this.api.refresh();
        this.validate(result);
        if (generation !== this.generation) return;
        this.token = result.access_token;
        this.accessDeadline = Date.now() + result.expires_in * 1000;
        this.absoluteDeadline = Date.parse(result.session_expires_at);
        this.lastRenewedActivity = activity;
        this.scheduleExpiry();
      } catch (error) {
        if (generation !== this.generation) return;
        if (error instanceof ApiError && [401, 403].includes(error.status)) {
          this.clearLocal('로그인 시간이 만료되었습니다. 다시 로그인해 주세요.');
        } else {
          this.publish({
            ...this.snapshot,
            refreshError: '서버에서 로그인 유지 상태를 확인하지 못했습니다. 연결을 확인해 주세요.',
          });
        }
      } finally {
        this.renewal = null;
      }
    })();
    return this.renewal;
  };

  keepAlive = async (): Promise<void> => {
    if (!this.checkExpiry()) return;
    const generation = this.generation;
    try {
      const result = await this.api.refresh();
      this.validate(result);
      if (generation !== this.generation) return;
      this.token = result.access_token;
      this.accessDeadline = Date.now() + result.expires_in * 1000;
      this.absoluteDeadline = Date.parse(result.session_expires_at);
      this.lastActivity = Date.now();
      this.lastRenewedActivity = this.lastActivity;
      this.publish({ ...this.snapshot, refreshError: null });
      this.scheduleExpiry();
    } catch (error) {
      if (generation !== this.generation) return;
      if (error instanceof ApiError && [401, 403].includes(error.status)) {
        this.clearLocal('로그인 시간이 만료되었습니다. 다시 로그인해 주세요.');
      } else {
        this.publish({
          ...this.snapshot,
          refreshError: '로그인 시간을 연장하지 못했습니다. 연결을 확인하고 다시 시도해 주세요.',
        });
      }
    }
  };

  async authorized<T>(operation: (token: string) => Promise<T>): Promise<T> {
    if (!this.checkExpiry() || this.snapshot.signingOut)
      throw new ApiError(401, '다시 로그인해 주세요.');
    const generation = this.generation;
    this.activity();
    if (Date.now() >= this.accessDeadline - 30_000) {
      // Use the existing single-flight refresh; never automatically repeat a business POST.
      this.lastRenewedActivity = -1;
      await this.maintain();
    }
    if (!this.token || generation !== this.generation || Date.now() >= this.accessDeadline) {
      throw new ApiError(401, '로그인 상태를 확인하지 못했습니다. 다시 시도해 주세요.');
    }
    try {
      const result = await operation(this.token);
      if (generation !== this.generation || !this.checkExpiry())
        throw new ApiError(401, '다시 로그인해 주세요.');
      return result;
    } catch (error) {
      if (
        generation === this.generation &&
        error instanceof ApiError &&
        [401, 403].includes(error.status)
      ) {
        this.clearLocal('다시 로그인해 주세요.');
      }
      throw error;
    }
  }

  async refresh(): Promise<void> {
    if (!this.token || this.snapshot.refreshing || !this.checkExpiry()) return;
    const generation = this.generation;
    this.activity();
    this.publish({ ...this.snapshot, refreshing: true, refreshError: null });
    try {
      await this.maintain();
      if (!this.token || generation !== this.generation) return;
      const user = await this.api.me(this.token);
      if (generation !== this.generation) return;
      this.publish({ ...this.snapshot, user, refreshing: false, updatedAt: Date.now() });
    } catch (error) {
      if (generation !== this.generation) return;
      if (error instanceof ApiError && [401, 403].includes(error.status)) {
        this.clearLocal(
          error.status === 403 ? '현재 이용이 제한된 계정입니다.' : '다시 로그인해 주세요.',
        );
      } else {
        this.publish({
          ...this.snapshot,
          refreshing: false,
          refreshError: '최신 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.',
        });
      }
    }
  }
}
