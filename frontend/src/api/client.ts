import type { SpendingReport } from '@agent/spending';

export interface User {
  id: string;
  email: string | null;
  role: string;
  status: string;
  created_at: string;
}

export interface Credentials {
  email: string;
  password: string;
}

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
  idle_timeout_seconds: number;
  idle_expires_at: string;
  session_expires_at: string;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export interface AuthApi {
  register(credentials: Credentials): Promise<User>;
  login(credentials: Credentials): Promise<LoginResult>;
  me(token: string): Promise<User>;
  refresh(): Promise<LoginResult>;
  logout(): Promise<void>;
}

function errorMessage(status: number, path: string, method: string): string {
  if (path.startsWith('/chatbot/conversations')) {
    if (status === 401) return '다시 로그인한 뒤 대화를 열어 주세요.';
    if (status === 404) return '대화 또는 본인 계좌를 찾을 수 없습니다. 대화를 다시 불러와 주세요.';
    if (status === 409)
      return '대화가 종료되었거나 다른 창에서 변경되었습니다. 대화를 다시 불러와 주세요.';
    if (status === 413) return '대화 저장 한도에 도달했습니다. 새 대화를 시작해 주세요.';
    if (status === 422) return '질문과 대화 정보를 확인해 주세요.';
    return '대화 저장소에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
  if (path.startsWith('/chatbot')) {
    if (status === 401) return '다시 로그인한 뒤 질문해 주세요.';
    if (status === 404) return '본인 소유의 계좌를 확인할 수 없습니다.';
    if (status === 422) return '질문과 조회 기간을 확인해 주세요.';
    return '개인 데이터를 조회하지 못했습니다. 잠시 후 다시 질문해 주세요.';
  }
  if (path.startsWith('/my-data/report')) {
    if (status === 401) return '다시 로그인한 뒤 리포트를 작성해 주세요.';
    if (status === 422) return '조회 월과 리포트 길이를 확인해 주세요.';
    return '소비 리포트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
  if (path.startsWith('/transfers')) {
    if (status === 401) return '다시 로그인해 주세요.';
    if (status === 404) return '계좌 또는 저장된 이체 결과를 찾을 수 없습니다.';
    if (status === 409)
      return '이체 요청이 거절되었거나 이전 요청과 내용이 다릅니다. 기존 결과를 확인해 주세요.';
    if (status === 422) return '출금 통장·입금 계좌번호와 정수 원 금액을 확인해 주세요.';
  }
  if (path === '/development/demo-data' && status === 409)
    return '샘플 통장의 상태를 확인해 주세요. 현재 계정에는 가상 데이터를 추가할 수 없습니다.';
  if (path.startsWith('/development/')) {
    if (status === 401) return '다시 로그인해 주세요.';
    if (status === 404) return '계좌나 요청 결과를 찾을 수 없습니다.';
    if (status === 409)
      return '충전 요청이 거절되었거나 이전 요청과 금액이 다릅니다. 충전 결과를 확인해 주세요.';
    if (status === 422)
      return '계좌와 충전 금액을 확인해 주세요. 최대 1,000만 원까지 충전할 수 있습니다.';
  }
  if (path.startsWith('/accounts')) {
    if (status === 401) return '다시 로그인해 주세요.';
    if (status === 404) return '계좌를 찾을 수 없습니다.';
    if (status === 409) return '개설 요청이 충돌했습니다. 이전 개설 결과를 확인해 주세요.';
    if (status === 422)
      return method === 'PATCH'
        ? '계좌명은 줄바꿈 없이 1~60자로 입력해 주세요.'
        : '계좌 요청 정보를 확인해 주세요.';
  }
  switch (status) {
    case 401:
      return '이메일 또는 비밀번호를 다시 확인해 주세요.';
    case 403:
      return '현재 이용이 제한된 계정입니다.';
    case 409:
      return '이미 가입된 이메일입니다. 로그인해 주세요.';
    case 422:
      return '이메일 형식과 비밀번호 길이를 확인해 주세요.';
    case 429:
      return '요청이 많습니다. 잠시 후 다시 시도해 주세요.';
    default:
      return '서비스에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

async function request<T>(
  path: string,
  method: string,
  body?: unknown,
  token?: string,
  extraHeaders: Record<string, string> = {},
): Promise<T> {
  const controller = new AbortController();
  const inference =
    path.startsWith('/my-data/report') ||
    (path.startsWith('/chatbot') && path.endsWith('/messages'));
  const timeout = setTimeout(() => controller.abort(), inference ? 110_000 : 15_000);
  try {
    const response = await fetch(`/api/v1${path}`, {
      method,
      headers: {
        Accept: 'application/json',
        ...extraHeaders,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(method === 'POST' ? { 'X-Flow-Request': '1' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      cache: 'no-store',
      credentials: 'same-origin',
      signal: controller.signal,
    });
    if (!response.ok)
      throw new ApiError(response.status, errorMessage(response.status, path, method));
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(0, '서버 응답을 확인하지 못했습니다. 연결 상태를 확인해 주세요.');
  } finally {
    clearTimeout(timeout);
  }
}

export const api: AuthApi = {
  register: (credentials) => request<User>('/auth/register', 'POST', credentials),
  login: (credentials) => request<LoginResult>('/auth/login', 'POST', credentials),
  me: (token) => request<User>('/users/me', 'GET', undefined, token),
  refresh: () => request<LoginResult>('/auth/refresh', 'POST'),
  logout: () => request<void>('/auth/logout', 'POST'),
};

export interface Account {
  id: string;
  account_number: string;
  display_name: string | null;
  currency: 'KRW';
  status: 'ACTIVE' | 'FROZEN' | 'CLOSED';
  balance: string;
  created_at: string;
}
export interface AccountList {
  items: Account[];
  next_cursor: string | null;
}
export const accountsApi = {
  list: (token: string, cursor?: string) =>
    request<AccountList>(
      `/accounts${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`,
      'GET',
      undefined,
      token,
    ),
  detail: (token: string, id: string) =>
    request<Account>(`/accounts/${encodeURIComponent(id)}`, 'GET', undefined, token),
  rename: (token: string, id: string, displayName: string) =>
    request<Account>(
      `/accounts/${encodeURIComponent(id)}`,
      'PATCH',
      { display_name: displayName },
      token,
    ),
  open: (token: string, key: string) =>
    request<Account>('/accounts', 'POST', { currency: 'KRW' }, token, { 'Idempotency-Key': key }),
};

export interface Transaction {
  id: string;
  account_id?: string;
  kind: 'FUNDING' | 'INCOME' | 'EXPENSE' | 'TRANSFER' | 'OPENING';
  merchant: string;
  category: string;
  amount: string;
  occurred_at: string;
  balance_after?: string;
  account_number?: string;
  account_name?: string | null;
}
export interface MyData {
  month: string;
  total_balance: string;
  income: string;
  expense: string;
  net_income: string;
  development_funding: string;
  expense_count: number;
  categories: { category: string; amount: string }[];
  profile: {
    display_name: string;
    occupation: string;
    description: string;
    synthetic: boolean;
  } | null;
  recent: Transaction[];
}
export interface FundingResult {
  id: string;
  kind: string;
  amount: string;
  account_id: string;
  balance: string;
}
export interface DemoSpendingResult {
  created: number;
  replayed: number;
  accounts: number;
  expense_count: number;
  months: string[];
}
export interface TransactionFilters {
  date_from?: string;
  date_to?: string;
  direction?: 'all' | 'in' | 'out';
  min_amount?: string;
  max_amount?: string;
  q?: string;
}
export interface TransactionPage {
  items: Transaction[];
  next_cursor: string | null;
}
function historyQuery(filters: TransactionFilters = {}, cursor?: string): string {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) {
    if (value && !(name === 'direction' && value === 'all')) params.set(name, value);
  }
  if (cursor) params.set('cursor', cursor);
  return params.size ? `?${params.toString()}` : '';
}

export interface CategoryComparison {
  category: string;
  current_amount: string;
  previous_amount: string;
  change_amount: string | null;
  change_percent: string | null;
  increase_share_percent: string | null;
}

export interface SpendingChangeDrivers {
  available: boolean;
  direction: 'increase' | 'decrease' | 'unchanged' | 'unavailable';
  gross_increase: string;
  gross_decrease: string;
  primary_driver: CategoryComparison | null;
  increases: CategoryComparison[];
  decreases: CategoryComparison[];
}

export interface SavingScenario {
  category: string;
  current_amount: string;
  reduction_percent: number;
  saving: string;
  reduced_amount: string;
}

export interface MyDataNarrative {
  id: string;
  cache_status: 'created' | 'cached' | 'historical';
  generated_at: string;
  checked_at: string | null;
  month: string;
  previous_month: string;
  comparison_basis: 'full_month' | 'same_days' | 'unavailable';
  comparison_days: number;
  paragraphs: string[];
  line_count: number;
  status: 'generated' | 'fallback' | 'disabled';
  model: string | null;
  as_of: string;
  source: string;
  category_comparisons: CategoryComparison[];
  change_drivers: SpendingChangeDrivers;
  saving_scenarios: SavingScenario[];
  savings_observed_days: number;
}

export interface PendingReport {
  status: 'pending';
  month: string;
  retry_after: number;
  previous_report_id: string | null;
}

export type MyDataReportResponse = MyDataNarrative | PendingReport;

export interface ReportHistoryEntry {
  id: string;
  month: string;
  status: 'generated' | 'fallback' | 'disabled';
  model: string | null;
  generated_at: string;
}

export const ledgerApi = {
  summary: (token: string, month?: string) =>
    request<MyData>(
      `/my-data${month ? `?month=${encodeURIComponent(month)}` : ''}`,
      'GET',
      undefined,
      token,
    ),
  analysis: (token: string, month: string) =>
    request<SpendingReport>(
      `/my-data/analysis?month=${encodeURIComponent(month)}`,
      'GET',
      undefined,
      token,
    ),
  report: (token: string, month: string, lines?: number) =>
    request<MyDataReportResponse>(
      `/my-data/report?month=${encodeURIComponent(month)}${lines === undefined ? '' : `&lines=${lines}`}`,
      'GET',
      undefined,
      token,
    ),
  refreshReport: (token: string, month: string) =>
    request<MyDataReportResponse>(
      `/my-data/report/refresh?month=${encodeURIComponent(month)}`,
      'POST',
      {},
      token,
    ),
  reportHistory: (token: string, month?: string) =>
    request<{ items: ReportHistoryEntry[] }>(
      `/my-data/reports${month ? `?month=${encodeURIComponent(month)}` : ''}`,
      'GET',
      undefined,
      token,
    ),
  savedReport: (token: string, id: string) =>
    request<MyDataNarrative>(`/my-data/reports/${encodeURIComponent(id)}`, 'GET', undefined, token),
  transactions: (token: string, id: string, cursor?: string, filters: TransactionFilters = {}) =>
    request<TransactionPage>(
      `/accounts/${encodeURIComponent(id)}/transactions${historyQuery(filters, cursor)}`,
      'GET',
      undefined,
      token,
    ),
  history: (token: string, filters: TransactionFilters = {}, cursor?: string) =>
    request<TransactionPage>(
      `/transactions${historyQuery(filters, cursor)}`,
      'GET',
      undefined,
      token,
    ),
  seedSpending: (token: string, currentMonthIfEmpty = false) =>
    request<DemoSpendingResult>(
      '/development/demo-data',
      'POST',
      currentMonthIfEmpty ? { current_month_if_empty: true } : {},
      token,
    ),
  capabilities: (token: string) =>
    request<{ development_funding: boolean; development_demo_data: boolean }>(
      '/capabilities',
      'GET',
      undefined,
      token,
    ),
  fund: (token: string, id: string, amount: string, key: string) =>
    request<FundingResult>('/development/funding', 'POST', { account_id: id, amount }, token, {
      'Idempotency-Key': key,
    }),
  fundingResult: (token: string, key: string) =>
    request<{ status: number; body: FundingResult }>(
      `/development/funding-requests/${encodeURIComponent(key)}`,
      'GET',
      undefined,
      token,
    ),
};

export interface TransferDraft {
  source_id: string;
  destination_account_number: string;
  amount: string;
}
export interface TransferReceipt {
  operation: 'TRANSFER';
  id: string;
  amount: string;
  occurred_at: string;
  source_id: string;
  source_account_number: string;
  source_name: string | null;
  source_balance: string;
  destination_id: string;
  destination_account_number: string;
  destination_name: string | null;
  destination_balance: string;
}
export type TransferOutcome =
  | { status: 201; body: TransferReceipt }
  | { status: 404 | 409 | 422; body: { operation: 'TRANSFER'; code: string } };
export const transfersApi = {
  submit: (token: string, draft: TransferDraft, key: string) =>
    request<TransferReceipt>('/transfers', 'POST', draft, token, { 'Idempotency-Key': key }),
  result: (token: string, key: string) =>
    request<TransferOutcome>(
      `/transfers/requests/${encodeURIComponent(key)}`,
      'GET',
      undefined,
      token,
    ),
};

export interface ChatQueryContext {
  topic:
    | 'faq'
    | 'refusal'
    | 'action'
    | 'summary'
    | 'balance'
    | 'accounts'
    | 'profile'
    | 'income'
    | 'funding'
    | 'expense'
    | 'net_income'
    | 'categories'
    | 'merchants'
    | 'daily'
    | 'monthly'
    | 'comparison'
    | 'transactions';
  month: string;
  category: string | null;
  merchant: string | null;
  day: number | null;
  direction: 'all' | 'in' | 'out';
  minimum: string | null;
  maximum: string | null;
  limit: number;
  account_id: string | null;
}
export interface PersonalChatReply {
  kind: 'data' | 'faq' | 'notice';
  paragraphs: string[];
  link: { to: string; label: string };
  source: string;
  as_of: string;
  context: ChatQueryContext | null;
}
export const chatbotApi = {
  ask: (token: string, question: string, context?: ChatQueryContext | null, accountId?: string) =>
    request<PersonalChatReply>(
      '/chatbot/messages',
      'POST',
      {
        question,
        ...(context ? { context } : {}),
        ...(accountId ? { account_id: accountId } : {}),
      },
      token,
    ),
};

export interface StoredChatRequest {
  conversation_id: string;
  request_id: string;
  question: string;
  account_id?: string;
  resume_id?: string;
}
export interface StoredExchange {
  request_id: string;
  question: string;
  reply: PersonalChatReply;
  occurred_at: string;
}
export interface ActiveConversation {
  id: string;
  resumed_from: string | null;
  context: ChatQueryContext | null;
  exchanges: StoredExchange[];
  created_at: string;
  updated_at: string;
}
export interface ChatSummary {
  id: string;
  title: string;
  summary: string;
  topics: string[];
  periods: string[];
  context: ChatQueryContext | null;
  turn_count: number;
  created_at: string;
  ended_at: string;
  saved_at: string;
  exchanges: StoredExchange[];
  summary_model: string | null;
}
export type ChatSummaryHeading = Pick<ChatSummary, 'id' | 'title' | 'ended_at' | 'saved_at'>;
export interface SummaryCursor {
  before: string;
  before_id: string;
}
export interface SummaryPage {
  items: ChatSummaryHeading[];
  next_cursor: SummaryCursor | null;
}
export const conversationApi = {
  current: (token: string) =>
    request<{ conversation: ActiveConversation | null }>(
      '/chatbot/conversations/current',
      'GET',
      undefined,
      token,
    ),
  send: (token: string, payload: StoredChatRequest) =>
    request<PersonalChatReply>('/chatbot/conversations/messages', 'POST', payload, token),
  end: (token: string, id: string) =>
    request<{ summary_pending: boolean }>(
      '/chatbot/conversations/end',
      'POST',
      { conversation_id: id },
      token,
    ),
  summaries: (token: string, cursor?: SummaryCursor) =>
    request<SummaryPage>(
      `/chatbot/conversations/summaries${cursor ? `?${new URLSearchParams({ ...cursor })}` : ''}`,
      'GET',
      undefined,
      token,
    ),
  detail: (token: string, id: string) =>
    request<ChatSummary>(
      `/chatbot/conversations/summaries/${encodeURIComponent(id)}`,
      'GET',
      undefined,
      token,
    ),
};
