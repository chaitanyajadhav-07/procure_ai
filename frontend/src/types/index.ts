export type UserRole = 'Admin' | 'Procurement Officer' | 'Viewer';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface PurchaseRequest {
  id: number;
  request_code: string;
  title: string;
  raw_text: string;
  category: string;
  quantity: number;
  budget: number;
  currency: string;
  mandatory_specs: Record<string, unknown>;
  preferences: Record<string, unknown>;
  delivery_days: number;
  warranty_years: number;
  status: string;
  created_by: number | null;
  recommended_vendor_id: number | null;
  evaluation_version?: number;
  is_demo_data: boolean;
  created_at: string;
  updated_at: string;
}

export interface Vendor {
  id: number;
  vendor_code: string;
  name: string;
  category: string;
  contact_name: string;
  email: string;
  phone: string;
  city: string;
  state: string;
  gstin: string;
  reliability_score: number;
  avg_delivery_days: number;
  on_time_rate: number;
  defect_rate: number;
  years_in_business: number;
  is_verified: boolean;
  is_active: boolean;
  notes: string;
  is_demo_data: boolean;
  created_at: string;
}

export interface Quotation {
  id: number;
  quotation_code: string;
  request_id: number | null;
  vendor_id: number;
  vendor_name?: string;
  category: string;
  product_name: string;
  unit_price: number | null;
  quantity: number | null;
  subtotal: number | null;
  tax_rate: number | null;
  tax_amount: number | null;
  shipping_cost: number | null;
  total_cost: number | null;
  reported_total: number | null;
  total_mismatch_flag: boolean;
  is_estimated_total?: boolean;
  quantity_mismatch_flag?: boolean;
  delivery_days: number | null;
  warranty_years: number | null;
  specs: Record<string, unknown>;
  parse_status: string;
  missing_fields: string[];
  risk_notes: string[];
  raw_summary: string;
  is_demo_data: boolean;
  created_at: string;
}

export interface Evaluation {
  id: number;
  request_id: number;
  vendor_id: number;
  vendor_name?: string;
  quotation_id: number | null;
  product_name?: string;
  unit_price?: number;
  total_cost?: number;
  delivery_days?: number;
  warranty_years?: number;
  vendor_reliability?: number;
  spec_score: number;
  cost_score: number;
  delivery_score: number;
  reliability_score: number;
  final_score: number;
  rank: number | null;
  is_eligible: boolean;
  eligibility_reasons: string[];
  risk_level: 'Low' | 'Medium' | 'High';
  risk_findings: Array<{
    severity: string;
    category: string;
    message: string;
    evidence: string;
  }>;
  explanation: string;
  score_breakdown: Record<string, unknown>;
  created_at: string;
}

export interface Approval {
  id: number;
  request_id: number;
  request_code?: string;
  request_title?: string;
  run_id: number | null;
  vendor_id: number;
  vendor_name?: string;
  quotation_id: number | null;
  evaluation_id?: number | null;
  evaluation_version?: number;
  trueforge_session_id: string | null;
  trueforge_turn_id: string | null;
  trueforge_thread_id: string | null;
  trueforge_tool_call_id: string | null;
  tool_name: string;
  tool_arguments: Record<string, unknown>;
  total_amount: number;
  risk_level: string;
  risk_warnings: string[];
  evaluation_summary: string;
  status: 'pending' | 'approved' | 'rejected';
  resume_status?: string;
  resume_error?: string | null;
  resume_attempts?: number;
  expires_at?: string | null;
  decided_by: number | null;
  decision_reason: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface PurchaseOrder {
  id: number;
  po_number: string;
  request_id: number;
  vendor_id: number;
  vendor_name?: string;
  quotation_id: number | null;
  approval_id: number;
  item_description: string;
  quantity: number;
  unit_price: number;
  subtotal: number;
  tax_amount: number;
  shipping_cost: number;
  total_amount: number;
  delivery_days: number;
  warranty_years: number;
  payment_terms: string;
  status: string;
  created_at: string;
}

export interface AgentRun {
  id: number;
  run_code: string;
  request_id: number;
  trueforge_session_id: string | null;
  trueforge_turn_id: string | null;
  trueforge_agent_name: string | null;
  status: string;
  current_task: string;
  active_agent: string;
  events_log: Array<Record<string, unknown>>;
  subagents_summary: Record<string, unknown>;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
  updated_at: string;
}
