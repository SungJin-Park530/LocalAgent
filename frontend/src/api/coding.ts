import { request } from './client'
import type {
  CodingCancelResult,
  CodingModelConfig,
  CodingState,
  CodingTask,
  CodingWorkspace,
  CreateTaskRequest,
  CreateWorkspaceRequest,
  DeletedResult,
  DiffResult,
  FileResult,
  SaveFileRequest,
  SaveFileResult,
  TreeResult,
  UndoResult,
  UpdateTaskRequest,
} from '../types'

const workspacePath = (workspaceId: string): string => `/api/coding/workspaces/${encodeURIComponent(workspaceId)}`
const taskPath = (workspaceId: string, taskId: string): string => `${workspacePath(workspaceId)}/tasks/${encodeURIComponent(taskId)}`

export const codingApi = {
  getState: (): Promise<CodingState> => request('/api/coding/state'),
  createWorkspace: (body: CreateWorkspaceRequest): Promise<CodingWorkspace> => request('/api/coding/workspaces', 'POST', body),
  deleteWorkspace: (workspaceId: string): Promise<DeletedResult> => request(workspacePath(workspaceId), 'DELETE'),
  updateModelConfig: (workspaceId: string, body: CodingModelConfig): Promise<CodingWorkspace> => request(`${workspacePath(workspaceId)}/model-config`, 'PATCH', body),
  createTask: (workspaceId: string, body: CreateTaskRequest): Promise<CodingTask> => request(`${workspacePath(workspaceId)}/tasks`, 'POST', body),
  updateTask: (workspaceId: string, taskId: string, body: UpdateTaskRequest): Promise<CodingTask> => request(taskPath(workspaceId, taskId), 'PATCH', body),
  deleteTask: (workspaceId: string, taskId: string): Promise<DeletedResult> => request(taskPath(workspaceId, taskId), 'DELETE'),
  getTree: (workspaceId: string): Promise<TreeResult> => request(`${workspacePath(workspaceId)}/tree`),
  getFile: (workspaceId: string, path: string): Promise<FileResult> => request(`${workspacePath(workspaceId)}/file?path=${encodeURIComponent(path)}`),
  saveFile: (workspaceId: string, body: SaveFileRequest): Promise<SaveFileResult> => request(`${workspacePath(workspaceId)}/file`, 'PUT', body),
  getDiff: (workspaceId: string): Promise<DiffResult> => request(`${workspacePath(workspaceId)}/diff`),
  undo: (workspaceId: string): Promise<UndoResult> => request(`${workspacePath(workspaceId)}/undo`, 'POST'),
  cancel: (taskId: string): Promise<CodingCancelResult> => request(`/api/coding/tasks/${encodeURIComponent(taskId)}/cancel`, 'POST'),
}