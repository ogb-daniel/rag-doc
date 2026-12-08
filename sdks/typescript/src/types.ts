export type DocumentStatus = "pending" | "processing" | "indexed" | "failed";
export type ProviderType = "openai" | "anthropic";
export type MetricsPeriod = "24h" | "7d" | "30d";

export interface RaygustClientOptions {
  apiKey?: string;
  accessToken?: string;
  baseUrl?: string;
  timeoutMs?: number;
  fetch?: typeof globalThis.fetch;
}

export interface ChatSendOptions {
  query: string;
  useRag?: boolean;
  conversationId?: string;
}

export interface ChatResponse {
  answer: string;
  model_used: string;
  context_injected: boolean;
  conversation_id: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  message_count: number;
}

export interface ConversationMessage {
  role: string;
  content: string;
  created_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  messages: ConversationMessage[];
}

export interface Document {
  id: string;
  filename: string;
  content_type: string;
  status: DocumentStatus;
  chunk_count: number;
  error_message: string | null;
  created_at: string;
}

export interface DocumentList {
  documents: Document[];
  total: number;
}

export interface PurgeVectorsResponse {
  message: string;
  deleted_documents: number;
}

export interface WorkspaceSettings {
  workspace_name: string;
  primary_provider: ProviderType;
  temperature: number;
  top_k: number;
}

export interface WorkspaceSettingsUpdate {
  workspace_name?: string;
  primary_provider?: ProviderType;
  temperature?: number;
  top_k?: number;
}

export interface LLMRequestPoint {
  time: string;
  openai: number;
  anthropic: number;
}

export interface TokenUsagePoint {
  date: string;
  input_tokens: number;
  output_tokens: number;
}

export interface LatencyPoint {
  time: string;
  seconds: number;
}

export interface CacheRatioSummary {
  hits: number;
  misses: number;
}

export interface MetricsSummary {
  total_calls: number;
  total_tokens: number;
  estimated_cost: number;
  fallback_rate: number;
  llm_requests: LLMRequestPoint[];
  token_usage: TokenUsagePoint[];
  latency: LatencyPoint[];
  cache_ratio: CacheRatioSummary;
}

export interface DashboardStats {
  total_documents: number;
  total_conversations: number;
  active_api_keys: number;
  tokens_used_month: number;
}

export interface SearchDocumentHit {
  id: string;
  filename: string;
  status: string;
  content_type: string;
  created_at: string;
}

export interface SearchConversationHit {
  id: string;
  title: string;
  created_at: string;
}

export interface SearchAPIKeyHit {
  id: string;
  name: string;
  created_at: string;
}

export interface GlobalSearchResult {
  query: string;
  documents: SearchDocumentHit[];
  conversations: SearchConversationHit[];
  api_keys: SearchAPIKeyHit[];
}

export interface ServiceHealth {
  status: string;
  message?: string;
}

export interface HealthResponse {
  status: string;
  postgres: ServiceHealth;
  redis: ServiceHealth;
  qdrant: ServiceHealth;
}
