// Only the pending request UUID is persisted; credentials and account data stay out of storage.
export function openingKey(storage: Pick<Storage, 'getItem' | 'setItem'>, userId: string): string {
  const name = `flow-opening:${userId}`;
  const existing = storage.getItem(name);
  if (
    existing &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(existing)
  )
    return existing;
  const key = crypto.randomUUID();
  storage.setItem(name, key);
  return key;
}
export function clearOpeningKey(
  storage: Pick<Storage, 'getItem' | 'removeItem'>,
  userId: string,
  key: string,
): void {
  const name = `flow-opening:${userId}`;
  if (storage.getItem(name) === key) storage.removeItem(name);
}
export function formatWon(balance: string): string {
  return `${BigInt(balance).toLocaleString('ko-KR')}원`;
}
