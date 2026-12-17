// Persist only one pending request UUID per user. Money and account details stay in memory.
type StorageReader = Pick<Storage, 'getItem'>;
const name = (userId: string) => `flow-transfer:${userId}`;
export function pendingTransferKey(storage: StorageReader, userId: string): string | null {
  const key = storage.getItem(name(userId));
  if (
    key !== null &&
    !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(key)
  )
    throw new Error('저장된 이체 요청을 확인할 수 없습니다. 기존 이체 결과를 확인해 주세요.');
  return key;
}
export function beginTransfer(
  storage: StorageReader & Pick<Storage, 'setItem'>,
  userId: string,
  expectedKey?: string,
): string {
  const previous = pendingTransferKey(storage, userId);
  if (expectedKey && previous !== expectedKey)
    throw new Error(
      '기존 이체 요청 번호가 달라졌습니다. 새 요청을 보내기 전에 결과를 확인해 주세요.',
    );
  if (previous) return previous;
  const key = crypto.randomUUID();
  storage.setItem(name(userId), key);
  if (pendingTransferKey(storage, userId) !== key)
    throw new Error('이체 요청을 안전하게 보관하지 못했습니다.');
  return key;
}
export function clearTransfer(
  storage: StorageReader & Pick<Storage, 'removeItem'>,
  userId: string,
  key: string,
): void {
  const previous = pendingTransferKey(storage, userId);
  if (previous !== null && previous !== key)
    throw new Error('다른 이체 요청이 진행 중입니다. 결과를 확인해 주세요.');
  storage.removeItem(name(userId));
  if (pendingTransferKey(storage, userId) !== null)
    throw new Error('이전 이체 요청을 정리하지 못했습니다.');
}

export function finishTransfer(
  storage: StorageReader & Pick<Storage, 'removeItem'>,
  userId: string,
  key: string,
  outcome: { status: number; body: { operation: string } },
): void {
  if (outcome.body.operation !== 'TRANSFER' || ![201, 404, 409, 422].includes(outcome.status))
    throw new Error('이체 결과를 확정하지 못했습니다. 다시 확인해 주세요.');
  clearTransfer(storage, userId, key);
}
