import type { TransactionFilters } from '../../api/client.ts';

export function defaultFilters(month?: string): TransactionFilters {
  if (!month) return { direction: 'all' };
  const [year, number] = month.split('-').map(Number);
  const last = new Date(Date.UTC(year, number, 0)).getUTCDate();
  return { direction: 'all', date_from: `${month}-01`, date_to: `${month}-${last}` };
}
export function filterError(filters: TransactionFilters): string {
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to)
    return '시작일은 종료일보다 늦을 수 없습니다.';
  for (const value of [filters.min_amount, filters.max_amount]) {
    if (value && !/^(0|[1-9][0-9]{0,19})$/.test(value))
      return '금액은 0원 이상의 정수로 입력해 주세요.';
  }
  if (
    filters.min_amount &&
    filters.max_amount &&
    BigInt(filters.min_amount) > BigInt(filters.max_amount)
  )
    return '최소 금액은 최대 금액보다 클 수 없습니다.';
  return '';
}
