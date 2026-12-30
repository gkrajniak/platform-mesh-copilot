import { type AnswerAction, type AnswerState, answerReducer, initialAnswer } from './answer'

export interface Turn {
  id: number
  question: string
  modelName: string | null
  answer: AnswerState
}

export interface ConversationState {
  chatId: string | null
  turns: Turn[]
}

export type ConversationAction =
  | { type: 'ask'; turnId: number; question: string; modelName?: string; chatId: string }
  | { type: 'load'; chatId: string; turns: Turn[] }
  | { type: 'answer'; turnId: number; action: AnswerAction }
  | { type: 'reset' }

export const initialConversation: ConversationState = { chatId: null, turns: [] }

export function conversationReducer(
  state: ConversationState,
  action: ConversationAction,
): ConversationState {
  switch (action.type) {
    case 'ask':
      return {
        chatId: state.chatId ?? action.chatId,
        turns: [
          ...state.turns,
          {
            id: action.turnId,
            question: action.question,
            modelName: action.modelName ?? null,
            answer: answerReducer(initialAnswer, { type: 'start' }),
          },
        ],
      }
    case 'answer':
      return {
        ...state,
        turns: state.turns.map((turn) =>
          turn.id === action.turnId
            ? { ...turn, answer: answerReducer(turn.answer, action.action) }
            : turn,
        ),
      }
    case 'load':
      return { chatId: action.chatId, turns: action.turns }
    case 'reset':
      return initialConversation
  }
}

export function isStreaming(state: ConversationState): boolean {
  return state.turns.some((turn) => turn.answer.status === 'streaming')
}

export function threadOf(turns: Turn[]): string | null {
  const kept = turns.find(
    (turn) =>
      turn.answer.threadId !== null &&
      (turn.answer.status === 'done' ||
        (turn.answer.status === 'stopped' && turn.answer.text.trim() !== '')),
  )
  return kept?.answer.threadId ?? null
}
