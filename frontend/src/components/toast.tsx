/**
 * Zero-inline-style toast store and viewport.
 *
 * The previous toast library injected a <style> element at runtime, which a strict
 * `style-src 'self'` CSP blocks. This component renders class-based markup only and
 * uses the existing dark design tokens, so it is fully CSP compliant.
 */

import { X } from "lucide-react";
import { useSyncExternalStore } from "react";

export type ToastTone = "success" | "error" | "info";

export interface ToastOptions {
  description?: string;
  duration?: number;
}

interface ToastItem {
  id: number;
  tone: ToastTone;
  title: string;
  description?: string;
}

const DEFAULT_DURATION_MS = 4500;

let items: ToastItem[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const timers = new Map<number, ReturnType<typeof setTimeout>>();

function emit(): void {
  for (const listener of listeners) listener();
}

function dismiss(id: number): void {
  const timer = timers.get(id);
  if (timer !== undefined) clearTimeout(timer);
  timers.delete(id);
  const next = items.filter((item) => item.id !== id);
  if (next.length !== items.length) {
    items = next;
    emit();
  }
}

function push(tone: ToastTone, title: string, options?: ToastOptions): number {
  const id = nextId++;
  items = [...items, { id, tone, title, description: options?.description }];
  const timer = setTimeout(
    () => dismiss(id),
    options?.duration ?? DEFAULT_DURATION_MS,
  );
  timers.set(id, timer);
  emit();
  return id;
}

export const toast = {
  success: (title: string, options?: ToastOptions) => push("success", title, options),
  error: (title: string, options?: ToastOptions) => push("error", title, options),
  info: (title: string, options?: ToastOptions) => push("info", title, options),
  dismiss,
};

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot(): ToastItem[] {
  return items;
}

export function resetToastsForTests(): void {
  for (const timer of timers.values()) clearTimeout(timer);
  timers.clear();
  items = [];
  emit();
}

export function Toaster() {
  const current = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return (
    <section className="toast-viewport" aria-label="Notifications" aria-live="polite">
      {current.map((item) => (
        <div
          key={item.id}
          className={`toast toast-${item.tone}`}
          role={item.tone === "error" ? "alert" : "status"}
        >
          <div className="toast-copy">
            <strong>{item.title}</strong>
            {item.description ? <small>{item.description}</small> : null}
          </div>
          <button
            className="toast-dismiss"
            type="button"
            aria-label="Dismiss notification"
            onClick={() => dismiss(item.id)}
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      ))}
    </section>
  );
}
