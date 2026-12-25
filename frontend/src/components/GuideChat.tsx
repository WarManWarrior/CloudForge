import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, LoaderCircle, Send, X } from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { ChatReply } from "../api/types";

interface VisibleMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  reply?: ChatReply;
}

export function isSafeDeepLink(value: string): boolean {
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\")) return false;
  try {
    const url = new URL(value, window.location.origin);
    return url.origin === window.location.origin && !/[\u0000-\u001f]/.test(value);
  } catch {
    return false;
  }
}

const OPEN_EVENT = "cloudforge:open-guide";

/** Opens the help panel from anywhere in the workspace. */
export function openGuide() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

export function GuideChat() {
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [session, setSession] = useState<{ id: string; projectId: string } | null>(null);
  const [messages, setMessages] = useState<VisibleMessage[]>([]);
  const [error, setError] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const projectId = useMemo(() => {
    const match = location.pathname.match(/^\/projects\/([^/]+)/);
    return match?.[1];
  }, [location.pathname]);
  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: api.projects,
    enabled: open && !projectId,
    staleTime: 30_000,
  });
  const projectForSession = projectId ?? session?.projectId ?? projectsQuery.data?.[0]?.id;
  const searchParams = new URLSearchParams(location.search);
  const sendMutation = useMutation({
    mutationFn: async (text: string) => {
      // The server binds each session to one project and rejects context from another.
      let activeSession = session?.projectId === projectForSession ? session?.id : undefined;
      if (!activeSession) {
        if (!projectForSession) throw new Error("Open a project to start a guided conversation.");
        const created = await api.createChatSession(projectForSession);
        activeSession = created.id;
        setSession({ id: created.id, projectId: projectForSession });
      }
      const context: { page: string; project_id?: string; run_id?: string } = {
        page: location.pathname,
      };
      if (projectId) context.project_id = projectId;
      const runMatch = location.pathname.match(/\/runs\/([^/]+)/);
      const runId = runMatch?.[1] ?? searchParams.get("run");
      if (runId) context.run_id = runId;
      return api.sendChat(activeSession, text, context);
    },
    onSuccess: (reply) => {
      setError(null);
      setMessages((current) => [
        ...current,
        { id: crypto.randomUUID(), role: "assistant", content: reply.reply, reply },
      ]);
      setMessage("");
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : "The Guide is unavailable."),
  });

  useEffect(() => {
    if (projectId && session && session.projectId !== projectId) {
      setSession(null);
      setMessages([]);
      setError(null);
    }
  }, [projectId, session]);

  useEffect(() => {
    const list = listRef.current;
    if (open && list && typeof list.scrollTo === "function") {
      list.scrollTo({ top: list.scrollHeight });
    }
  }, [messages, open]);

  function close() {
    setOpen(false);
    openerRef.current?.focus();
  }

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        close();
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const focusable = Array.from(
        panelRef.current.querySelectorAll<HTMLElement>(
          'button:not(:disabled), textarea:not(:disabled), input:not(:disabled), a[href]',
        ),
      );
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  useEffect(() => {
    const handleOpen = () => {
      openerRef.current = document.activeElement as HTMLElement | null;
      setOpen(true);
    };
    window.addEventListener(OPEN_EVENT, handleOpen);
    return () => window.removeEventListener(OPEN_EVENT, handleOpen);
  }, []);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleaned = message.trim();
    if (!cleaned || sendMutation.isPending) return;
    setMessages((current) => [
      ...current,
      { id: crypto.randomUUID(), role: "user", content: cleaned },
    ]);
    sendMutation.mutate(cleaned);
  }

  function followLink(link: string) {
    if (!isSafeDeepLink(link)) return;
    navigate(link);
    setOpen(false);
  }

  if (!open) return null;

  return (
        <div
          className="guide-scrim"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              close();
            }
          }}
        >
        <section
          id="cloudforge-guide"
          ref={panelRef}
          className="guide-panel"
          role="dialog"
          aria-modal="true"
          aria-labelledby="cloudforge-guide-title"
        >
          <header className="guide-header">
            <h2 id="cloudforge-guide-title">CloudForge Guide</h2>
            <button type="button" className="icon-button" aria-label="Close guide" onClick={close}>
              <X size={17} aria-hidden="true" />
            </button>
          </header>
          <div className="guide-thread" ref={listRef} aria-live="polite">
            {messages.length === 0 && (
              <div className="guide-welcome">
                <p>
                  Ask about a pipeline stage, a generated file, or a deployment. Don&apos;t paste
                  access tokens or secret values here.
                </p>
                {projectsQuery.isLoading && !projectId && <small>Finding a project…</small>}
                {!projectForSession && !projectsQuery.isLoading && (
                  <small>Start or open a project to attach project context.</small>
                )}
              </div>
            )}
            {messages.map((item) => (
              <article key={item.id} className={`guide-message guide-message-${item.role}`}>
                <p>{item.content}</p>
                {item.reply && (
                  <div className="guide-message-meta">
                    <span className={`provider-badge provider-${item.reply.provider}`}>
                      {item.reply.provider}
                    </span>
                    {item.reply.suggested_prompts.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        className="suggestion-chip"
                        onClick={() => {
                          setMessage(prompt);
                        }}
                      >
                        {prompt}
                      </button>
                    ))}
                    {item.reply.deep_links
                      .filter(isSafeDeepLink)
                      .map((link) => (
                        <button key={link} type="button" className="deep-link" onClick={() => followLink(link)}>
                          <ArrowUpRight size={13} aria-hidden="true" />
                          {linkLabel(link)}
                        </button>
                      ))}
                  </div>
                )}
              </article>
            ))}
            {sendMutation.isPending && (
              <div className="guide-pending" role="status">
                <LoaderCircle className="icon-spin" size={15} aria-hidden="true" />
                <span>Preparing guidance…</span>
              </div>
            )}
            {error && <p className="inline-error" role="alert">{error}</p>}
          </div>
          <form className="guide-compose" onSubmit={submit}>
            <label className="sr-only" htmlFor="guide-message">Ask CloudForge Guide</label>
            <textarea
              ref={inputRef}
              id="guide-message"
              rows={2}
              maxLength={4000}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              placeholder="Ask about this view…"
            />
            <button
              className="send-button"
              type="submit"
              aria-label="Send message"
              disabled={!message.trim() || sendMutation.isPending || !projectForSession}
            >
              <Send size={16} aria-hidden="true" />
            </button>
          </form>
          <p className="guide-privacy">Answers can be wrong. Check them before a live deployment.</p>
        </section>
        </div>
  );
}

function linkLabel(path: string): string {
  if (path.includes("/gates/")) return "Gate evidence";
  if (path.includes("/artifacts")) return "Artifacts";
  if (path.includes("/runs/")) return "Pipeline run";
  return "Project";
}
