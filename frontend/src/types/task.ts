export type Priority = 'UNASSIGNED' | 'LOW' | 'MEDIUM' | 'HIGH';

export interface MicroStep {
  id: number;
  google_task_id: string;
  title: string;
  is_done: boolean;
  position: number;
}

export interface Task {
  // Sourced from Google Tasks API
  google_task_id: string;
  google_list_id: string;
  category: string;
  title: string;
  notes?: string | null;
  due_date?: string | null;
  is_completed: boolean;

  // Sourced from local TaskEnrichmentModel
  priority: Priority;
  previous_priority?: Priority | null;
  is_top3: boolean;
  estimated_minutes?: number | null;
  assigned_block_start?: string | null;
  google_calendar_event_id?: string | null;
  steps: MicroStep[];
}

export interface CalendarEventSummary {
  id: string;
  title: string;
  start: string;
  end: string;
  is_focus_block: boolean;
}

export interface FreeSlot {
  start: string;
  end: string;
  minutes: number;
}

export interface CalendarCapacity {
  next_event: CalendarEventSummary | null;
  free_slots: FreeSlot[];
  total_free_minutes: number;
}