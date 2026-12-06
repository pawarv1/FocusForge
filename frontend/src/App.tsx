import React, { useState, useEffect } from 'react';
import { api } from './api/client';
import { Navbar, type NavTab } from './components/Navbar';
import { TaskListView } from './components/TaskListView';
import { RemindersView } from './components/RemindersView';
import { JournalView } from './components/JournalView';
import { AnalyticsView } from './components/AnalyticsView';
import type { Task, Priority } from './types/task';

const DYNAMIC_BADGE_PALETTE = [
  'bg-purple-100 text-purple-700 border-purple-200',
  'bg-emerald-100 text-emerald-700 border-emerald-200',
  'bg-blue-100 text-blue-700 border-blue-200',
  'bg-amber-100 text-amber-800 border-amber-200',
  'bg-rose-100 text-rose-700 border-rose-200',
  'bg-cyan-100 text-cyan-800 border-cyan-200',
];

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>('tasks');
  const [tasks, setTasks] = useState<Task[]>([]);
  const [googleConnected, setGoogleConnected] = useState<boolean | null>(null);

  const checkGoogleStatus = async (): Promise<boolean> => {
    try {
      const res = await api.get<{ connected: boolean }>('/auth/google/status');
      setGoogleConnected(res.data.connected);
      return res.data.connected;
    } catch (err) {
      console.error('Failed to check Google OAuth status:', err);
      setGoogleConnected(false);
      return false;
    }
  };

  const fetchTasks = async () => {
    try {
      const res = await api.get<Task[]>('/tasks');
      setTasks(res.data);
    } catch (err) {
      console.error('Failed to sync tasks:', err);
    }
  };

  useEffect(() => {
    const syncOnTabChange = async () => {
      const connected = await checkGoogleStatus();
      if (connected) {
        await fetchTasks();
      } else {
        setTasks([]);
      }
    };
    syncOnTabChange();
  }, [activeTab]);

  const handleToggleComplete = async (googleTaskId: string, googleListId: string) => {
    try {
      await api.patch(`/tasks/${encodeURIComponent(googleTaskId)}/complete`, null, {
        params: { google_list_id: googleListId },
      });
      setTasks((prev) => prev.filter((t) => t.google_task_id !== googleTaskId));
    } catch (err) {
      console.error('Failed to complete task:', err);
    }
  };

  const handleToggleTop3 = async (googleTaskId: string, googleListId: string) => {
    try {
      const res = await api.patch<{
        google_task_id: string;
        priority: Priority;
        previous_priority: Priority | null;
        is_top3: boolean;
      }>(`/tasks/${encodeURIComponent(googleTaskId)}/top3`, null, {
        params: { google_list_id: googleListId },
      });

      setTasks((prev) =>
        prev.map((t) =>
          t.google_task_id === googleTaskId
            ? {
                ...t,
                is_top3: res.data.is_top3,
                priority: res.data.priority,
                previous_priority: res.data.previous_priority,
              }
            : t
        )
      );
    } catch (err) {
      console.error('Failed to toggle Top 3 status:', err);
    }
  };

  const getPriorityBadge = (p: Priority) => {
    switch (p) {
      case 'HIGH':
        return 'bg-red-100 text-red-700 border-red-200';
      case 'MEDIUM':
        return 'bg-blue-100 text-blue-700 border-blue-200';
      case 'LOW':
        return 'bg-gray-100 text-gray-600 border-gray-200';
      case 'UNASSIGNED':
      default:
        return 'bg-amber-50 text-amber-700 border-dashed border-amber-300';
    }
  };

  const getCategoryBadge = (categoryName: string) => {
    const normalized = categoryName.trim().toUpperCase();
    switch (normalized) {
      case 'RESEARCH':
        return 'bg-purple-100 text-purple-700 border-purple-200';
      case 'COURSEWORK':
        return 'bg-emerald-100 text-emerald-700 border-emerald-200';
      case 'DEVELOPMENT':
        return 'bg-blue-100 text-blue-700 border-blue-200';
      case 'CAREER':
        return 'bg-amber-100 text-amber-800 border-amber-200';
      default: {
        let hash = 0;
        for (let i = 0; i < normalized.length; i++) {
          hash = normalized.charCodeAt(i) + ((hash << 5) - hash);
        }
        return DYNAMIC_BADGE_PALETTE[Math.abs(hash) % DYNAMIC_BADGE_PALETTE.length];
      }
    }
  };

  const googleLoginUrl = `${api.defaults.baseURL || 'http://localhost:8000/api'}/auth/google/login`;

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900 font-sans antialiased">
      {/* Top Navigation */}
      <Navbar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        appName="FocusForge"
        googleConnected={googleConnected}
        googleLoginUrl={googleLoginUrl}
      />

      {/* OAuth Reconnect Banner (shown only when token.json is missing/expired) */}
      {googleConnected === false && (
        <div className="max-w-4xl mx-auto px-6 pt-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-xl bg-amber-50 border border-amber-300 text-amber-950 shadow-sm">
            <div className="space-y-0.5">
              <p className="text-sm font-bold flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
                Google Account Disconnected
              </p>
              <p className="text-xs text-amber-800">
                Your OAuth token is missing or expired. Reconnect to sync your live Google Tasks and deadlines.
              </p>
            </div>
            <a
              href={googleLoginUrl}
              className="inline-flex items-center justify-center px-4 py-2 text-xs font-semibold text-white bg-slate-900 hover:bg-slate-800 rounded-lg transition shrink-0"
            >
              Connect Google Account
            </a>
          </div>
        </div>
      )}

      {/* Main Container */}
      <main className="max-w-4xl mx-auto p-6">
        {activeTab === 'tasks' && <TaskListView />}
        {activeTab === 'reminders' && (
          <RemindersView
            tasks={tasks}
            onToggleComplete={handleToggleComplete}
            onToggleTop3={handleToggleTop3}
            getCategoryBadge={getCategoryBadge}
            getPriorityBadge={getPriorityBadge}
          />
        )}
        {activeTab === 'journal' && <JournalView />}
        {activeTab === 'analytics' && <AnalyticsView />}
      </main>
    </div>
  );
};

export default App;