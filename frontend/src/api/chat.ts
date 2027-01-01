import { request } from './client'
import type {
  ChatCancelResult,
  ChatRoom,
  ChatRoomOptions,
  ChatRoomState,
  CreateRoomRequest,
  CreateRoomResult,
  DeleteRoomResult,
  UpdateRoomRequest,
} from '../types'

const roomPath = (roomId: string): string => `/api/chat/rooms/${encodeURIComponent(roomId)}`

export type WorkspaceKind = 'memory' | 'document'
export interface WorkspaceItem { content: string; updated_by: 'user' | 'agent'; updated_at: string | null; version: number }
export type RoomWorkspace = Record<WorkspaceKind, WorkspaceItem>

export const chatApi = {
  getOptions: (): Promise<ChatRoomOptions> => request('/api/chat/options'),
  getRooms: (): Promise<ChatRoomState> => request('/api/chat/rooms'),
  getRoom: (roomId: string): Promise<ChatRoom> => request(roomPath(roomId)),
  getWorkspace: (roomId: string): Promise<RoomWorkspace> => request(`${roomPath(roomId)}/workspace`),
  saveWorkspace: (roomId: string, kind: WorkspaceKind, content: string, expected_version: number): Promise<RoomWorkspace> => request(`${roomPath(roomId)}/workspace/${kind}`, 'PUT', { content, expected_version }),
  createRoom: (body: CreateRoomRequest): Promise<CreateRoomResult> => request('/api/chat/rooms', 'POST', body),
  updateRoom: (roomId: string, body: UpdateRoomRequest): Promise<ChatRoom> => request(roomPath(roomId), 'PATCH', body),
  declineToolApproval: (roomId: string, messageIndex: number): Promise<ChatRoom> => request(`${roomPath(roomId)}/messages/${messageIndex}/tool-approval`, 'POST', { action: 'decline' }),
  deleteRoom: (roomId: string): Promise<DeleteRoomResult> => request(roomPath(roomId), 'DELETE'),
  cancel: (roomId: string): Promise<ChatCancelResult> => request(`${roomPath(roomId)}/cancel`, 'POST'),
}