import type { ActiveConversation, PersonalChatReply } from '../../api/client.ts';
import type { ChatMessage } from './types.ts';
import { welcome } from './conversation.ts';

export function replyMessage(reply: PersonalChatReply, id: number): ChatMessage {
  return {
    id,
    role: 'assistant',
    paragraphs: reply.paragraphs,
    link: reply.link,
    source: reply.source,
    asOf: reply.as_of,
    scope:
      reply.kind === 'data' && reply.context
        ? ['balance', 'accounts', 'profile'].includes(reply.context.topic)
          ? '현재 정보'
          : reply.context.day
            ? `${reply.context.month}-${String(reply.context.day).padStart(2, '0')}`
            : reply.context.month
        : undefined,
  };
}
export function restoredMessages(conversation: ActiveConversation | null): ChatMessage[] {
  if (!conversation) return [welcome];
  return [
    welcome,
    ...conversation.exchanges.flatMap((turn, index): ChatMessage[] => [
      { id: index * 2 + 1, role: 'user', paragraphs: [turn.question] },
      replyMessage(turn.reply, index * 2 + 2),
    ]),
  ];
}
