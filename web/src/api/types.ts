export type Page<T> = { items: T[]; total: number; limit: number; offset: number }
export type Label = { en: string; es: string }
export type Reminder = { id: string; kind: 'task_due' | 'rule'; rule_key: string | null; label: Label | null; due_on: string; status: 'open' | 'done' | 'resolved'; snoozed_until: string | null; deal: { id: string; title: string } | null; contact: { id: string; name: string } | null; task_body: string | null }
export type ReminderList = { today: string; items: Reminder[] }
export type ReminderDigest = { date: string; body: string; provider: string; model: string }
// Wire values from consent/schemas.py (the plan's phone/unknown differ).
export type Channel = 'email' | 'sms' | 'call'
export type Contact = { id: string; company_id: string | null; first_name: string; last_name: string; email: string | null; phone: string | null; preferred_language: 'en' | 'es'; custom: Record<string, unknown>; created_at: string; updated_at: string }
export type Deal = { id: string; contact_id: string; company_id: string | null; title: string; amount_cents: number; currency: string; stage_key: string; owner_user_id: string | null; expected_close: string | null; custom: Record<string, unknown>; closed_at: string | null; outcome: 'won' | 'lost' | null; created_at: string; updated_at: string }
export type Stage = { key: string; label: Label; order: number; is_won: boolean; is_lost: boolean }
export type Field = { key: string; type: 'string' | 'number' | 'date' | 'enum' | 'boolean'; label: Label; required: boolean; options: string[] | null }
export type Pack = { key: string; name: Label; pipeline: Stage[]; fields: Record<'company' | 'contact' | 'deal', Field[]> }
export type PipelineGroup = { stage: Stage; deals: Deal[]; total_cents: number }
export type Activity = { id: string; contact_id: string | null; deal_id: string | null; type: 'note' | 'call' | 'email' | 'task' | 'stage_change'; body: string; due_at: string | null; done_at: string | null; author_user_id: string; consent_warning: boolean; created_at: string; updated_at: string }
export type Consent = { id: string; contact_id: string; channel: Channel; status: 'granted' | 'revoked'; source: string; captured_at: string; captured_by: string }
export type ConsentHistory = { current: Record<Channel, 'granted' | 'revoked' | 'none'>; history: Consent[] }
export type Suggestion = { id: string; contact_id: string; kind: 'summary' | 'score' | 'followup'; channel: Channel | null; language: 'en' | 'es'; output: Record<string, unknown>; provider: string; model: string; prompt_version: string; status: 'proposed' | 'accepted' | 'rejected'; created_at: string; decided_at: string | null }
export type Me = { sub: string; user_id: string; tenant_id: string; role: string; permissions: string[] }
