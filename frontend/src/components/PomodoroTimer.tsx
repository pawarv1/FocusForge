import { useState, useEffect, useImperativeHandle, forwardRef, useRef } from 'react';
import { playChime, initAudio } from '../utils/sounds';
import { JournalModal } from './JournalModal';
import { api } from '../api/client';
import type { Task } from '../types/task';

export interface PomodoroTimerRef {
  toggleTimer: () => void;
  resetTimer: () => void;
}

interface PomodoroTimerProps {
  activeTask?: Task | null;
  scheduledBlockNow?: Task | null;
  onStartScheduledBlock?: (task: Task) => void;
  onCompleteTask?: (googleTaskId: string) => void;
  onClearActiveTask?: () => void;
}

type TimerMode = 'WORK' | 'BREAK';

// Dynamic wellness & recovery micro-prompts
const WELLNESS_PROMPTS = [
  { icon: '💧', title: 'Hydration Reset', body: 'Drink a full glass of water before starting your next block.' },
  { icon: '👀', title: '20-20-20 Eye Rest', body: 'Look at an object 20 feet away for 20 seconds to relieve eye strain.' },
  { icon: '🧘', title: 'Lower Body & Achilles Stretch', body: 'Stand up and perform light calf/ankle wall stretches or gentle toe raises.' },
  { icon: '🫁', title: 'Posture Decompress', body: 'Roll your shoulders backward 5 times and take 3 deep belly breaths.' },
  { icon: '🖐️', title: 'Wrist & Forearm Stretch', body: 'Extend your arms and gently flex your wrists up and down for 15 seconds.' },
  { icon: '🌬️', title: 'Box Breathing Reset', body: 'Inhale 4s, hold 4s, exhale 4s, hold 4s. Repeat 3 times to lower stress.' },
  { icon: '🚶', title: 'Micro-Movement', body: 'Step away from your screen and take a short 1-minute walk around the room.' },
];

const formatTime = (seconds: number): string => {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
};

export const PomodoroTimer = forwardRef<PomodoroTimerRef, PomodoroTimerProps>(
  ({ activeTask, scheduledBlockNow, onStartScheduledBlock, onClearActiveTask }, ref) => {
    const WORK_TIME = 25 * 60;
    const BREAK_TIME = 5 * 60;

    const [mode, setMode] = useState<TimerMode>('WORK');
    const [activeWorkMinutes, setActiveWorkMinutes] = useState<number>(25);
    const [timeLeft, setTimeLeft] = useState<number>(WORK_TIME);
    const [isRunning, setIsRunning] = useState<boolean>(false);
    const [isJournalOpen, setIsJournalOpen] = useState<boolean>(false);
    const [completedSessionId, setCompletedSessionId] = useState<number | null>(null);

    // Track active wellness prompt index during break mode
    const [promptIndex, setPromptIndex] = useState<number>(0);

    // Preserve original tab title for live countdown updates
    const defaultTitleRef = useRef<string>(document.title || 'FocusForge');

    const requestNotificationPermission = () => {
      if (typeof window === 'undefined' || !('Notification' in window)) return;
      if (Notification.permission === 'default') {
        Notification.requestPermission().catch(() => {});
      }
    };

    const sendBrowserNotification = (title: string, body: string) => {
      if (typeof window === 'undefined' || !('Notification' in window)) return;
      if (Notification.permission === 'granted') {
        new Notification(title, { body });
      }
    };

    useImperativeHandle(ref, () => ({
      toggleTimer: () => {
        initAudio();
        requestNotificationPermission();
        setIsRunning((prev) => !prev);
      },
      resetTimer: () => {
        setIsRunning(false);
        setTimeLeft(mode === 'WORK' ? activeWorkMinutes * 60 : BREAK_TIME);
      },
    }));

    // Update browser tab title with live countdown while timer is active
    useEffect(() => {
      if (isRunning) {
        const label =
          mode === 'WORK'
            ? activeTask?.title || 'Focus Block'
            : 'Wellness Break';
        document.title = `(${formatTime(timeLeft)}) ${label}`;
      } else {
        document.title = defaultTitleRef.current;
      }

      return () => {
        document.title = defaultTitleRef.current;
      };
    }, [isRunning, timeLeft, mode, activeTask]);

    // Rotate wellness prompt when entering break mode
    useEffect(() => {
      if (mode === 'BREAK') {
        setPromptIndex(Math.floor(Math.random() * WELLNESS_PROMPTS.length));
      }
    }, [mode]);

    useEffect(() => {
      let interval: number | null = null;

      if (isRunning && timeLeft > 0) {
        interval = setInterval(() => {
          setTimeLeft((prev) => prev - 1);
        }, 1000);
      } else if (isRunning && timeLeft === 0) {
        setIsRunning(false);
        playChime();

        if (mode === 'WORK') {
          sendBrowserNotification(
            'Focus Block Complete',
            activeTask
              ? `Finished ${activeWorkMinutes}m on "${activeTask.title}". Time for a 5m break!`
              : `Finished ${activeWorkMinutes}m focus session. Time for a 5m break!`
          );
          handleWorkComplete();
        } else {
          sendBrowserNotification(
            'Break Over',
            'Ready to jump back into your next Focus Block?'
          );
          setMode('WORK');
          setActiveWorkMinutes(25);
          setTimeLeft(WORK_TIME);
        }
      }

      return () => {
        if (interval) clearInterval(interval);
      };
    }, [isRunning, timeLeft, mode]);

    const handleWorkComplete = async () => {
      try {
        const response = await api.post('/sessions', {
          duration_minutes: activeWorkMinutes,
          google_task_id: activeTask ? activeTask.google_task_id : null,
          task_title: activeTask ? activeTask.title : null,
          category_name: activeTask ? activeTask.category : null,
          notes: null,
        });

        setCompletedSessionId(response.data.id);
        setIsJournalOpen(true);
      } catch (err) {
        console.error('Failed to log focus session:', err);
      }

      setMode('BREAK');
      setTimeLeft(BREAK_TIME);
    };

    const handleStartScheduledBlock = () => {
      if (!scheduledBlockNow || !onStartScheduledBlock) return;
      initAudio();
      requestNotificationPermission();
      onStartScheduledBlock(scheduledBlockNow);

      const durationMins = scheduledBlockNow.estimated_minutes || 25;
      setActiveWorkMinutes(durationMins);
      setMode('WORK');
      setTimeLeft(durationMins * 60);
      setIsRunning(true);
    };

    const handleJournalSaved = () => {
      setIsJournalOpen(false);
      setCompletedSessionId(null);
    };

    const togglePlay = () => {
      initAudio();
      requestNotificationPermission();
      setIsRunning((prev) => !prev);
    };

    const handleModeSwitch = (newMode: TimerMode) => {
      setIsRunning(false);
      setMode(newMode);
      if (newMode === 'WORK') {
        setActiveWorkMinutes(25);
        setTimeLeft(WORK_TIME);
      } else {
        setTimeLeft(BREAK_TIME);
      }
    };

    const currentPrompt = WELLNESS_PROMPTS[promptIndex];

    return (
      <div className="p-6 bg-slate-900 text-white rounded-2xl shadow-lg border border-slate-800 space-y-4">
        {/* Scheduled Focus Block Banner */}
        {scheduledBlockNow &&
          activeTask?.google_task_id !== scheduledBlockNow.google_task_id && (
            <div className="p-3 bg-indigo-950/90 border border-indigo-400/50 rounded-xl flex items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="text-[10px] font-bold uppercase tracking-wider text-indigo-300">
                  📅 Scheduled Now
                </p>
                <p className="text-sm font-semibold text-white truncate">
                  {scheduledBlockNow.title}{' '}
                  <span className="text-xs font-normal text-indigo-300">
                    ({scheduledBlockNow.estimated_minutes || 25}m)
                  </span>
                </p>
              </div>
              <button
                onClick={handleStartScheduledBlock}
                className="shrink-0 text-xs font-bold px-3 py-1.5 bg-indigo-500 hover:bg-indigo-400 text-white rounded-lg transition shadow-sm"
              >
                Load &amp; Start
              </button>
            </div>
          )}

        {/* Mode Switcher */}
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex gap-2">
            <button
              onClick={() => handleModeSwitch('WORK')}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                mode === 'WORK'
                  ? 'bg-amber-400 text-slate-950'
                  : 'bg-slate-800 text-slate-400 hover:text-white'
              }`}
            >
              🧠 Focus Mode ({activeWorkMinutes}m)
            </button>
            <button
              onClick={() => handleModeSwitch('BREAK')}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                mode === 'BREAK'
                  ? 'bg-emerald-400 text-slate-950'
                  : 'bg-slate-800 text-slate-400 hover:text-white'
              }`}
            >
              🌿 Wellness Break (5m)
            </button>
          </div>
          <span className="text-xs text-slate-400 font-mono">
            {isRunning ? '🟢 Active' : '⏸ Paused'}
          </span>
        </div>

        {/* Active Task Link Banner */}
        {activeTask && mode === 'WORK' && (
          <div className="flex items-center justify-between bg-slate-800/80 px-3 py-2 rounded-lg border border-amber-400/30">
            <span className="text-xs text-amber-300 font-medium truncate">
              🎯 Focusing on: <strong className="text-white">{activeTask.title}</strong>
            </span>
            <button
              onClick={onClearActiveTask}
              className="text-[10px] text-slate-400 hover:text-white underline ml-2"
            >
              Detach
            </button>
          </div>
        )}

        {/* Big Timer Display */}
        <div className="text-center py-2">
          <div className="text-6xl font-black tracking-tight font-mono text-white">
            {formatTime(timeLeft)}
          </div>
        </div>

        {/* Wellness Prompt Box (Active during Break) */}
        {mode === 'BREAK' && (
          <div className="p-3 bg-emerald-950/60 border border-emerald-500/40 rounded-xl space-y-1 animate-fade-in">
            <div className="flex items-center justify-between text-emerald-300 text-xs font-bold">
              <span className="flex items-center gap-1.5">
                <span>{currentPrompt.icon}</span> {currentPrompt.title}
              </span>
              <button
                onClick={() => setPromptIndex((prev) => (prev + 1) % WELLNESS_PROMPTS.length)}
                className="text-[10px] text-emerald-400 hover:underline"
              >
                🔄 Next Prompt
              </button>
            </div>
            <p className="text-xs text-emerald-100/90 leading-relaxed">
              {currentPrompt.body}
            </p>
          </div>
        )}

        {/* Timer Control Buttons */}
        <div className="flex items-center justify-center gap-3">
          <button
            onClick={togglePlay}
            className={`px-6 py-2.5 rounded-xl font-bold text-sm transition shadow-md ${
              isRunning
                ? 'bg-amber-500 hover:bg-amber-600 text-slate-950'
                : 'bg-emerald-500 hover:bg-emerald-600 text-slate-950'
            }`}
          >
            {isRunning ? '⏸ Pause' : '▶ Start Focus'}
          </button>
          <button
            onClick={() => {
              setIsRunning(false);
              setTimeLeft(mode === 'WORK' ? activeWorkMinutes * 60 : BREAK_TIME);
            }}
            className="px-4 py-2.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-xl font-semibold text-xs transition"
          >
            ↺ Reset
          </button>
        </div>

        {/* Reflection Journal Modal */}
        <JournalModal
          isOpen={isJournalOpen}
          sessionId={completedSessionId}
          taskTitle={activeTask?.title}
          onSave={handleJournalSaved}
          onSkip={() => setIsJournalOpen(false)}
        />
      </div>
    );
  }
);