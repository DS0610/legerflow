import type { MyDataNarrative, MyDataReportResponse } from '../../api/client.ts';

export async function waitForReport(
  initial: Promise<MyDataReportResponse>,
  reload: () => Promise<MyDataReportResponse>,
  isActive: () => boolean,
  wait: () => Promise<void> = () => new Promise((resolve) => globalThis.setTimeout(resolve, 2000)),
): Promise<MyDataNarrative | null> {
  let result = await initial;
  let previousId = result.status === 'pending' ? result.previous_report_id : null;
  for (let attempt = 0; attempt < 60; attempt++) {
    if (!isActive()) return null;
    if (result.status !== 'pending' && (!previousId || result.id !== previousId)) return result;
    if (result.status === 'pending' && result.previous_report_id)
      previousId = result.previous_report_id;
    await wait();
    if (!isActive()) return null;
    result = await reload();
  }
  throw new Error('리포트 작성이 진행 중입니다. 잠시 후 다시 확인해 주세요.');
}
