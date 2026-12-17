import type { Transaction } from '../../api/client.ts';
import { formatWon } from '../accounts/opening-key.ts';

const kinds: Record<Transaction['kind'], string> = {
  FUNDING: '가상 충전',
  INCOME: '수입',
  EXPENSE: '소비',
  TRANSFER: '통장 이동',
  OPENING: '기초 잔액',
};

export function TransactionList({ items }: { items: Transaction[] }) {
  return (
    <ul className="transaction-list">
      {items.map((item) => (
        <li key={`${item.id}:${item.account_number || ''}`}>
          <div>
            <strong>{item.merchant}</strong>
            <small>
              {new Date(item.occurred_at).toLocaleDateString('ko-KR', { timeZone: 'Asia/Seoul' })}
              {' · '}
              {item.category}
              {' · '}
              {kinds[item.kind]}
            </small>
            {item.account_number && (
              <small>
                {item.account_name || '원화 계좌'} · {item.account_number}
              </small>
            )}
          </div>
          <div className="transaction-amount">
            <strong className={BigInt(item.amount) > 0n ? 'income-text' : ''}>
              {BigInt(item.amount) > 0n ? '+' : ''}
              {formatWon(item.amount)}
            </strong>
            {item.balance_after !== undefined && (
              <small>거래 후 {formatWon(item.balance_after)}</small>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
