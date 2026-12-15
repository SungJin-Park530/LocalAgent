import { request } from './client'
import type { MessageFeedback } from '../types'

export const messagesApi = {
  updateFeedback: (messageId: string, feedback: MessageFeedback): Promise<{ id: string; feedback: MessageFeedback }> =>
    request(`/api/messages/${encodeURIComponent(messageId)}/feedback`, 'PATCH', { feedback }),
}