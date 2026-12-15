export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }
export type MessageFeedback = 1 | -1 | null

export interface OllamaStatus {
  status?: 'stopped' | 'starting' | 'running'
  port?: number
  pid?: number | null
  connected: boolean
  message: string
  models: string[]
}

export interface OllamaStartResult {
  status: 'already_running' | 'starting' | 'running'
  message: string
  models: string[]
}

export interface FolderPickResult {
  path: string | null
}

export type ToolGroup = 'browser' | 'files' | 'web'

export interface ChatTextBlock {
  type: 'text' | 'think'
  content: string
}

export interface ChatToolBlock {
  type: 'tool'
  name: string
  args: Record<string, JsonValue>
  result: JsonValue
}

export type ChatBlock = ChatTextBlock | ChatToolBlock

export interface ToolApproval {
  status: 'pending' | 'approved' | 'declined' | 'expired'
  required_tools: ToolGroup[]
  required_tool_labels: string[]
  original_prompt: string
}

export interface ChatRoleMessage {
  id?: string
  feedback?: MessageFeedback
  role: string
  content?: string
  blocks?: ChatBlock[]
  tool_approval?: ToolApproval
}

export interface LegacyChatToolResult {
  type: 'tool_result'
  name: string
  content: JsonValue
}

export type ChatMessage = ChatRoleMessage | LegacyChatToolResult

export interface ChatRoom {
  name: string
  thread_id: string
  model: string
  persona: string | null
  custom_prompt: string | null
  selected_tools: ToolGroup[]
  tools: Record<string, JsonValue>[]
  messages: ChatMessage[]
  context: Record<string, JsonValue>
}

export interface ChatRoomState {
  rooms: Record<string, ChatRoom>
  active_room_id: string | null
}

export interface CreateRoomRequest {
  name: string
  model?: string
  persona?: string | null
  custom_prompt?: string | null
  selected_tools?: ToolGroup[]
}

export interface UpdateRoomRequest {
  name?: string
  model?: string
  persona?: string | null
  custom_prompt?: string | null
  selected_tools?: ToolGroup[]
}

export interface CreateRoomResult {
  room_id: string
  room: ChatRoom
}

export interface DeleteRoomResult {
  room_id: string
  deleted: true
}

export interface ChatCancelResult {
  room_id: string
  cancelled: true
}

export type WorkflowMode = 'plan_act' | 'auto_act'

export interface CodingStep {
  step: number
  tool: string
  detail?: string
  context?: string
  ok: boolean | null
  summary?: string
}

export interface CodingMessage {
  id?: string
  feedback?: MessageFeedback
  role: string
  content: JsonValue
  message?: Record<string, JsonValue>
  steps_log?: CodingStep[]
}

export interface CodingTask {
  id: string
  title: string
  messages: CodingMessage[]
  pending_plan: string | null
  workflow_mode: WorkflowMode
  pinned_files: string[]
  selected_model: string
  created_at: string
  updated_at: string
}

export interface CodingModelConfig {
  plan_model: string
  act_model: string
}

export interface CodingWorkspace {
  id: string
  name: string
  root_path: string
  connected: boolean
  coding_model_config: CodingModelConfig
  active_task_id: string
  tasks: Record<string, CodingTask>
  created_at: string
  updated_at: string
}

export interface CodingState {
  version: 1
  active_workspace_id: string | null
  workspaces: Record<string, CodingWorkspace>
}

export interface CreateWorkspaceRequest {
  root_path: string
}

export interface CreateTaskRequest {
  title?: string
}

export interface UpdateTaskRequest {
  title?: string
  pinned_files?: string[]
  workflow_mode?: WorkflowMode
  selected_model?: string
}

export interface DeletedResult {
  deleted: string
}

export interface TreeResult {
  tree: string
}

export interface FileResult {
  path: string
  content: string
  line_count: number
}

export interface SaveFileRequest {
  path: string
  content: string
}

export interface SaveFileResult {
  path: string
  line_count: number
}

export interface FileDiff {
  file_path: string
  original: string
  modified: string
}

export interface DiffResult {
  unified_diff: string
  files: FileDiff[]
}

export interface UndoResult {
  restored: string[]
}

export interface CodingCancelResult {
  cancel_requested: true
}

export interface ChatRoomOptions {
  default_model: string
  model_profiles: { key: string; name: string }[]
  personas: { key: string; display: string }[]
  custom_prompts: string[]
}