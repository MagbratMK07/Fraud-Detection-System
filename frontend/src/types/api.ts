export type RiskLevel = "Legitimate" | "Review" | "Block";
export type AnalystStatus = "unreviewed" | "confirmed_fraud" | "marked_safe";
export type DomainMaturity = "production" | "experimental" | "rules_only" | "hidden";
export type ScoringMode = "ml_plus_rules" | "rules_only";

export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: "admin" | "analyst" | string;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface DomainFieldSpec {
  name: string;
  label: string;
  field_type: "string" | "number" | "integer" | "boolean" | "datetime" | "select";
  required: boolean;
  sensitive: boolean;
  description: string;
  options: string[];
  default: string | number | boolean | null;
  example: string | number | boolean | null;
}

export interface DomainMetadata {
  domain_id: string;
  display_name: string;
  description: string;
  entity_label: string;
  supports_amount: boolean;
  default_currency: string;
  default_review_threshold: number;
  default_block_threshold: number;
  review_threshold: number;
  block_threshold: number;
  rule_weight: number;
  active_model_version: string | null;
  maturity: DomainMaturity;
  scoring_mode: ScoringMode;
  visible_in_ui: boolean;
  recommended_dataset: string;
  fields: DomainFieldSpec[];
}

export interface ReasonItem {
  source: "model" | "rule";
  feature: string;
  label: string;
  impact: number;
  direction: "increases_risk" | "decreases_risk";
  detail: string;
}

export interface RuleCheck {
  rule_id: string;
  label: string;
  risk_boost: number;
  detail: string;
}

export interface FraudEvent {
  id: number;
  external_event_id: string | null;
  fraud_domain: string;
  source: string;
  batch_id: number | null;
  event_time: string;
  entity_masked: string;
  amount: number | null;
  currency: string | null;
  channel: string | null;
  location: string | null;
  raw_attributes_json: Record<string, unknown>;
  engineered_features_json: Record<string, unknown>;
  ml_probability: number;
  rule_score: number;
  fraud_probability: number;
  risk_level: RiskLevel;
  top_reasons_json: ReasonItem[];
  triggered_rules_json: RuleCheck[];
  model_version: string;
  review_threshold_used: number;
  block_threshold_used: number;
  ground_truth_is_fraud: number | null;
  analyst_status: AnalystStatus;
  reviewed_by_user_id: number | null;
  reviewed_by_username?: string | null;
  reviewed_at: string | null;
  analyst_notes: string | null;
  created_at: string;
}

export interface PaginatedEvents {
  total: number;
  limit: number;
  offset: number;
  items: FraudEvent[];
}

export interface UploadRowError {
  row: number;
  error: string;
}

export interface UploadBatch {
  id: number;
  fraud_domain: string;
  filename: string;
  uploaded_by_user_id: number;
  column_mapping_json: Record<string, string>;
  total_rows: number;
  processed_rows: number;
  error_rows: number;
  errors_json: UploadRowError[];
  summary_json: {
    Legitimate?: number;
    Review?: number;
    Block?: number;
    avg_fraud_probability?: number;
  };
  created_at: string;
}

export interface UploadBatchResponse {
  batch: UploadBatch;
  download_url: string;
  events_preview: FraudEvent[];
}

export interface ReplayDomainInfo {
  fraud_domain: string;
  display_name: string;
  maturity: DomainMaturity;
  scoring_mode: ScoringMode;
  replay_available: boolean;
  total_rows: number;
}

export interface LiveFeedTickResponse {
  fraud_domain: string;
  events: FraudEvent[];
  next_offset: number;
  total_available: number;
  wrapped: boolean;
}

export interface AnalyticsOverview {
  fraud_domain_filter: string;
  kpis: {
    total_events: number;
    flagged_count: number;
    block_count: number;
    review_count: number;
    legitimate_count: number;
    flagged_rate: number;
    pending_alerts_count: number;
    confirmed_fraud_count: number;
    marked_safe_count: number;
    total_amount: number;
    flagged_amount: number;
    blocked_amount: number;
    confirmed_fraud_amount: number;
  };
  domain_breakdown: Array<{
    fraud_domain: string;
    total: number;
    flagged: number;
    block: number;
    review: number;
    legitimate: number;
    total_amount: number;
    flagged_amount: number;
    flagged_rate: number;
  }>;
  risk_trends: Array<{
    bucket: string;
    total: number;
    flagged: number;
    block: number;
    review: number;
    legitimate: number;
    flagged_amount: number;
  }>;
  top_categories_or_channels: Array<{
    name: string;
    total: number;
    flagged: number;
    flagged_rate: number;
  }>;
  top_locations: Array<{
    name: string;
    total: number;
    flagged: number;
    flagged_rate: number;
  }>;
}

export interface ConfusionMatrix {
  tn: number;
  fp: number;
  fn: number;
  tp: number;
}

export interface ThresholdTierMetrics {
  threshold: number;
  precision: number;
  recall: number;
  f1: number;
  alerts_total: number;
  daily_alert_volume: number;
  confusion_matrix: ConfusionMatrix;
}

export interface CalibrationBin {
  bin_low: number;
  bin_high: number;
  count: number;
  mean_pred: number;
  empirical_rate: number;
  abs_gap: number;
}

export interface CalibrationReport {
  brier_score: number;
  ece: number;
  bins: CalibrationBin[];
  near_80_bucket: {
    range: number[];
    count: number;
    mean_pred: number | null;
    empirical_rate: number | null;
  };
}

export interface MoneyImpact {
  total_fraud_value: number;
  total_genuine_value: number;
  fraud_value_caught_block: number;
  fraud_value_caught_block_share: number;
  fraud_value_caught_flagged: number;
  fraud_value_caught_flagged_share: number;
  fraud_value_missed: number;
  fraud_value_missed_share: number;
  genuine_value_wrongly_blocked: number;
  genuine_value_wrongly_reviewed: number;
  genuine_value_wrongly_flagged_total: number;
  genuine_value_wrongly_flagged_share: number;
}

export interface MlModelRun {
  id: number;
  fraud_domain: string;
  display_name: string;
  maturity: DomainMaturity;
  scoring_mode: ScoringMode;
  version: string;
  algorithm: string;
  is_active: boolean;
  trained_at: string;
  train_rows: number;
  val_rows: number;
  test_rows: number;
  train_fraud_rate: number;
  val_fraud_rate: number;
  test_fraud_rate: number;
  recommended_review_threshold: number;
  recommended_block_threshold: number;
  val_metrics_json: Record<string, unknown>;
  test_metrics_json: {
    precision: number;
    recall: number;
    f1: number;
    pr_auc: number;
    roc_auc: number;
    duration_days: number;
    review_threshold: number;
    block_threshold: number;
    confusion_matrix: ConfusionMatrix;
    flagged_tier: ThresholdTierMetrics;
    block_tier: ThresholdTierMetrics;
    review_only_band: {
      count: number;
      fraud_caught: number;
      precision_in_band: number;
      daily_alert_volume: number;
    };
  };
  val_thresholds: {
    duration_days: number;
    pr_auc: number;
    roc_auc: number;
    review_threshold: number;
    block_threshold: number;
    flagged_tier: ThresholdTierMetrics;
    block_tier: ThresholdTierMetrics;
    review_only_band: {
      count: number;
      fraud_caught: number;
      precision_in_band: number;
      daily_alert_volume: number;
    };
  };
  val_calibration: {
    selected_method: string;
    validation_eval_comparison: Record<string, CalibrationReport>;
  };
  val_money_impact: MoneyImpact;
  test_calibration: {
    method: string;
    uncalibrated: CalibrationReport;
    calibrated: CalibrationReport;
  };
  test_money_impact: MoneyImpact;
  error_analysis?: Record<string, Record<string, unknown>>;
  comparison_json: Array<{
    algorithm: string;
    label: string;
    is_winner: boolean;
    threshold: number;
    precision: number;
    recall: number;
    f1: number;
    pr_auc: number;
    roc_auc: number;
    confusion_matrix: ConfusionMatrix;
  }>;
  feature_importance_json: Array<{ feature: string; importance: number }>;
  config_json: Record<string, unknown>;
}

export interface RulesDomainSpec {
  fraud_domain: string;
  display_name: string;
  maturity: DomainMaturity;
  scoring_mode: ScoringMode;
  score_label?: string;
  version?: string;
  additive_formula?: string;
  rationale?: string;
  rule_weights?: Array<{ rule_id: string; condition: string; weight: number | string }>;
  review_threshold?: number;
  block_threshold?: number;
  scored_events: number;
  flagged_events: number;
}

export interface ModelsResponse {
  ml_models: MlModelRun[];
  rules_domains: RulesDomainSpec[];
}

export interface DomainSetting {
  fraud_domain: string;
  review_threshold: number;
  block_threshold: number;
  rule_weight: number;
  active_model_version: string | null;
  updated_at: string;
}

export interface AuditLogEntry {
  id: number;
  actor_user_id: number | null;
  actor_username: string;
  fraud_domain: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface PaginatedAuditLogs {
  total: number;
  limit: number;
  offset: number;
  items: AuditLogEntry[];
}
