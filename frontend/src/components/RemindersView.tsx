import React from 'react';
import type { Task, Priority } from '../types/task';

interface RemindersViewProps {
  tasks: Task[];
  onToggleComplete: (googleTaskId: string, googleListId: string) => void;
  onToggleTop3?: (googleTaskId: string, googleListId: string) => void;
  getCategoryBadge: (c: string) => string;
  getPriorityBadge: (p: Priority) => string;
}

/** Parse "YYYY-MM-DD" (or ISO timestamp) into local midnight to avoid UTC day-shifting. */
const parseLocalDay = (dateStr: string): Date => {
  const [year, month, day] = dateStr.slice(0, 10).split('-').map(Number);
  return new Date(year, month - 1, day);
};

const getDayDiffFromToday = (dateStr: string): number => {
  const dueDay = parseLocalDay(dateStr);
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const msPerDay = 1000 * 60 * 60 * 24;
  return Math.round((dueDay.getTime() - today.getTime()) / msPerDay);
};

const formatDeadline = (dateStr: string): string => {
  const date = parseLocalDay(dateStr);
  return date.toLocaleDateString([], {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  });
};

export const RemindersView: React.FC<RemindersViewProps> = ({
  tasks,
  onToggleComplete,
  onToggleTop3,
  getCategoryBadge,
  getPriorityBadge,
}) => {
  const scheduledTasks = tasks
    .filter((t) => !t.is_completed && t.due_date)
    .sort((a, b) => parseLocalDay(a.due_date!).getTime() - parseLocalDay(b.due_date!).getTime());

  const urgentCount = scheduledTasks.filter((t) => getDayDiffFromToday(t.due_date!) <= 1).length;

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-gray-900">Hard Deadlines & Reminders</h2>
          <p className="text-xs text-gray-500">
            Time-sensitive milestones, submission cutoffs, and scheduled deliverables
          </p>
        </div>
        <div className="flex items-center gap-2">
          {urgentCount > 0 && (
            <span className="text-xs font-semibold px-3 py-1 bg-amber-100 text-amber-900 border border-amber-300 rounded-full">
              {urgentCount} Due Soon
            </span>
          )}
          <span className="text-xs font-semibold px-3 py-1 bg-slate-900 text-white rounded-full">
            {scheduledTasks.length} Scheduled
          </span>
        </div>
      </div>

      {scheduledTasks.length === 0 ? (
        <div className="text-center py-12 bg-gray-50 border border-dashed rounded-xl text-gray-400 text-sm">
          No upcoming deadlines scheduled. Add a due date in Google Tasks to track hard deadlines here!
        </div>
      ) : (
        <div className="space-y-3">
          {scheduledTasks.map((task) => {
            const dueStr = task.due_date!;
            const dayDiff = getDayDiffFromToday(dueStr);
            const overdue = dayDiff < 0;
            const dueToday = dayDiff === 0;
            const dueTomorrow = dayDiff === 1;
            const completedSteps = task.steps?.filter((s) => s.is_done).length ?? 0;
            const totalSteps = task.steps?.length ?? 0;

            return (
              <div
                key={task.google_task_id}
                className={`p-4 rounded-xl border transition shadow-sm space-y-2 ${
                  overdue
                    ? 'bg-red-50/80 border-red-300'
                    : dueToday
                    ? 'bg-amber-50/90 border-amber-300 ring-2 ring-amber-400/20'
                    : 'bg-white border-gray-200'
                }`}
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2 min-w-0">
                    <input
                      type="checkbox"
                      checked={task.is_completed}
                      onChange={() =>
                        onToggleComplete(task.google_task_id, task.google_list_id)
                      }
                      className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500 cursor-pointer shrink-0"
                    />
                    <span className="font-bold text-sm text-slate-900 truncate">
                      {task.title}
                    </span>
                    {task.is_top3 && (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-100 text-indigo-800 border border-indigo-200 shrink-0">
                        ★ Top 3
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {onToggleTop3 && !task.is_top3 && (overdue || dueToday) && (
                      <button
                        type="button"
                        onClick={() => onToggleTop3(task.google_task_id, task.google_list_id)}
                        className="text-[10px] font-semibold px-2 py-0.5 rounded bg-white hover:bg-indigo-50 text-indigo-700 border border-indigo-200 transition cursor-pointer"
                      >
                        + Pin Top 3
                      </button>
                    )}

                    {/* Urgency Badge */}
                    {overdue ? (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-red-100 text-red-700 border border-red-300">
                        🚨 {Math.abs(dayDiff)}d Overdue
                      </span>
                    ) : dueToday ? (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-amber-200 text-amber-900 border border-amber-300">
                        ⚡ Due Today
                      </span>
                    ) : dueTomorrow ? (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-200">
                        ⏳ Due Tomorrow
                      </span>
                    ) : (
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200">
                        📅 In {dayDiff}d
                      </span>
                    )}
                  </div>
                </div>

                {task.notes && (
                  <p className="text-xs text-slate-600 pl-6">
                    {task.notes}
                  </p>
                )}

                <div className="flex items-center justify-between text-xs pt-1 pl-6">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded border ${getCategoryBadge(
                        task.category
                      )}`}
                    >
                      {task.category}
                    </span>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded border ${getPriorityBadge(
                        task.priority
                      )}`}
                    >
                      {task.priority}
                    </span>
                    <span className="text-[10px] font-medium px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                      ⏱ {task.estimated_minutes}m
                    </span>
                    {totalSteps > 0 && (
                      <span className="text-[10px] font-medium px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200">
                        ✓ {completedSteps}/{totalSteps} steps
                      </span>
                    )}
                  </div>

                  <span
                    className={`font-mono text-xs ${
                      overdue
                        ? 'text-red-700 font-bold'
                        : dueToday
                        ? 'text-amber-800 font-semibold'
                        : 'text-slate-500'
                    }`}
                  >
                    Due: {formatDeadline(dueStr)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};