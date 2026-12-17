import type { HelpReply } from '@agent/chatbot';

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  paragraphs: string[];
  source?: string;
  asOf?: string;
  scope?: string;
  retryQuestion?: string;
  link?: HelpReply['link'];
}
