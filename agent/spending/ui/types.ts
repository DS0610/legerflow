export interface SpendingReport {
  month: string;
  as_of_date: string;
  previous_month: string;
  comparison_basis: 'full_month' | 'same_days' | 'unavailable';
  elapsed_days: number;
  comparison_days: number;
  comparison_total: string;
  total: string;
  count: number;
  average_transaction: string;
  daily_average: string;
  largest_transaction: string;
  previous_total: string;
  previous_count: number;
  change_amount: string | null;
  change_percent: string | null;
  monthly: { label: string; amount: string; count: number }[];
  daily: { label: string; amount: string; count: number }[];
  categories: {
    category: string;
    amount: string;
    previous_amount: string;
    share_percent: string;
  }[];
  merchants: { merchant: string; amount: string; count: number }[];
  insights: { title: string; description: string; tone: 'neutral' | 'increase' | 'decrease' }[];
}
