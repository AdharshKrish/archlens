import { useEffect, useRef, useState, type ReactNode } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ChevronDown,
  ChevronRight,
  Crosshair,
  FileCode2,
  Loader2,
  MessageSquare,
  Send,
  Wrench,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { ToolActivity } from '../../types/graph';

interface UiMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  tools?: ToolActivity[];
  streaming?: boolean;
}

const CITATION_RE = /(\[\[node:([^|\]]+)\|([^\]]+)\]\]|\[\[file:([^:\]]+):([^:\]]+):(\d+)-(\d+)\]\])/g;

function renderWithCitations(
  text: string,
  onNodeClick: (nodeId: string) => void,
  onFileClick: (repoId: string, path: string, start: number, end: number) => void
): ReactNode[] {
  const parts: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  CITATION_RE.lastIndex = 0;
  let keyCounter = 0;

  while ((match = CITATION_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    if (match[2] && match[3]) {
      const nodeId = match[2];
      const label = match[3];
      parts.push(
        <button
          key={`n-${keyCounter++}`}
          type="button"
          onClick={() => onNodeClick(nodeId)}
          className="mx-0.5 inline-flex items-center gap-1 rounded border border-sky-500/40 bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] font-medium text-sky-200 hover:bg-sky-500/25"
        >
          <Crosshair className="h-2.5 w-2.5" />
          {label}
        </button>
      );
    } else if (match[4] && match[5] && match[6] && match[7]) {
      const repoId = match[4];
      const filePath = match[5];
      const start = Number(match[6]);
      const end = Number(match[7]);
      parts.push(
        <button
          key={`f-${keyCounter++}`}
          type="button"
          onClick={() => onFileClick(repoId, filePath, start, end)}
          className="mx-0.5 inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] font-medium text-amber-200 hover:bg-amber-500/25"
        >
          <FileCode2 className="h-2.5 w-2.5" />
          {filePath}:{start}-{end}
        </button>
      );
    }
    lastIndex = CITATION_RE.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

function ToolActivityPills({ tools }: { tools: ToolActivity[] }) {
  const [expanded, setExpanded] = useState(false);
  if (!tools.length) return null;
  return (
    <div className="mb-2 rounded-lg border border-borderSubtle bg-canvas/80 px-2 py-1.5">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between text-[10px] font-medium text-slate-300"
      >
        <span className="inline-flex items-center gap-1.5">
          <Wrench className="h-3 w-3 text-indigo-300" />
          {tools.length} tool call(s)
          {tools.some((t) => !t.done) && <Loader2 className="h-2.5 w-2.5 animate-spin text-sky-400" />}
        </span>
        {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
      </button>
      {expanded && (
        <div className="mt-1.5 space-y-1 border-t border-borderSubtle/60 pt-1.5">
          {tools.map((t, idx) => (
            <div key={`${t.tool}-${idx}`} className="font-mono text-[10px] text-slate-400">
              <span className="text-indigo-300">{t.tool}</span>
              {t.summary ? `: ${t.summary}` : ' (running...)'}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function ChatPanel() {
  const {
    chatOpen,
    setChatOpen,
    activeWorkspaceId,
    focusedChatNodeId,
    setFocusedChatNodeId,
    rawNodes,
    focusNodesOnCanvas,
    openCodePeek,
  } = useWorkspaceStore();

  const [audience, setAudience] = useState<'architect' | 'end_user'>('architect');
  const [input, setInput] = useState('');
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!chatOpen || !activeWorkspaceId) return;
    let active = true;
    void api
      .getChatHistory(activeWorkspaceId)
      .then((records) => {
        if (!active) return;
        setMessages(
          records.map((r) => ({
            id: r.id,
            role: r.role,
            content: r.content,
          }))
        );
      })
      .catch(() => {
        if (active) setMessages([]);
      });
    return () => {
      active = false;
    };
  }, [chatOpen, activeWorkspaceId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  if (!chatOpen) return null;

  const focusedNode = rawNodes.find((n) => n.id === focusedChatNodeId);

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || !activeWorkspaceId || sending) return;
    setInput('');
    setSending(true);

    const userMsg: UiMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: trimmed,
    };
    const asstId = `a-${Date.now()}`;
    const asstMsg: UiMessage = {
      id: asstId,
      role: 'assistant',
      content: '',
      tools: [],
      streaming: true,
    };
    setMessages((prev) => [...prev, userMsg, asstMsg]);

    try {
      await api.streamChat(
        activeWorkspaceId,
        {
          message: trimmed,
          audience,
          focused_node_id: focusedChatNodeId,
        },
        (ev) => {
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== asstId) return m;
              if (ev.event === 'tool_call') {
                const payload = JSON.parse(ev.data) as { tool: string; args?: Record<string, unknown> };
                return {
                  ...m,
                  tools: [...(m.tools ?? []), { tool: payload.tool, args: payload.args, done: false }],
                };
              }
              if (ev.event === 'tool_result') {
                const payload = JSON.parse(ev.data) as { tool: string; summary: string };
                const tools = [...(m.tools ?? [])];
                const idx = tools.findIndex((t) => t.tool === payload.tool && !t.done);
                if (idx >= 0) {
                  tools[idx] = { ...tools[idx], summary: payload.summary, done: true };
                }
                return { ...m, tools };
              }
              if (ev.event === 'token') {
                const payload = JSON.parse(ev.data) as { text: string };
                return { ...m, content: m.content + payload.text };
              }
              if (ev.event === 'done') {
                return { ...m, streaming: false };
              }
              return m;
            })
          );
        }
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Chat stream failed.';
      setMessages((prev) =>
        prev.map((m) => (m.id === asstId ? { ...m, content: msg, streaming: false } : m))
      );
    } finally {
      setSending(false);
    }
  };

  const renderNodeChildren = (children: ReactNode): ReactNode => {
    const onNode = (nodeId: string) => void focusNodesOnCanvas([nodeId]);
    const onFile = (repoId: string, path: string, startLine: number, endLine: number) =>
      openCodePeek({ repoId, path, startLine, endLine });
    if (typeof children === 'string') {
      return renderWithCitations(children, onNode, onFile);
    }
    if (Array.isArray(children)) {
      return children.map((child, idx) =>
        typeof child === 'string' ? (
          <span key={idx}>{renderWithCitations(child, onNode, onFile)}</span>
        ) : (
          child
        )
      );
    }
    return children;
  };

  return (
    <aside className="flex h-full w-96 shrink-0 flex-col border-l border-borderSubtle bg-surface">
      <div className="flex items-center justify-between border-b border-borderSubtle px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-sky-300" />
          <span className="text-xs font-semibold text-slate-100">ArchLens RAG Chat</span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="flex rounded-md border border-borderSubtle bg-canvas p-0.5 text-[10px]">
            <button
              type="button"
              onClick={() => setAudience('architect')}
              className={`rounded px-1.5 py-0.5 font-medium ${
                audience === 'architect' ? 'bg-sky-500/20 text-sky-200' : 'text-slate-400'
              }`}
            >
              Architect
            </button>
            <button
              type="button"
              onClick={() => setAudience('end_user')}
              className={`rounded px-1.5 py-0.5 font-medium ${
                audience === 'end_user' ? 'bg-teal-500/20 text-teal-200' : 'text-slate-400'
              }`}
            >
              End-User
            </button>
          </div>
          <button
            type="button"
            onClick={() => setChatOpen(false)}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {focusedChatNodeId && (
        <div className="flex items-center justify-between border-b border-borderSubtle bg-sky-500/10 px-3 py-1.5 text-[11px] text-sky-200">
          <span className="truncate">
            Focused: <strong>{focusedNode?.label ?? focusedChatNodeId}</strong>
          </span>
          <button
            type="button"
            onClick={() => setFocusedChatNodeId(null)}
            className="rounded p-0.5 hover:bg-sky-500/20"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      )}

      <div className="flex-1 space-y-3 overflow-y-auto p-3">
        {messages.length === 0 && (
          <div className="rounded-xl border border-borderSubtle bg-panel p-3.5 text-xs text-slate-400">
            Ask anything about architecture, endpoints, database tables, blast radius, or user flows.
            The assistant uses 5 read-only graph and code tools and cites clickable nodes &amp; files.
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`rounded-xl border p-3 text-xs ${
              msg.role === 'user'
                ? 'ml-6 border-sky-500/35 bg-sky-500/10 text-slate-100'
                : 'mr-2 border-borderSubtle bg-panel text-slate-200'
            }`}
          >
            {msg.role === 'assistant' && msg.tools && <ToolActivityPills tools={msg.tools} />}
            {msg.role === 'assistant' ? (
              <div className="space-y-1.5 leading-relaxed [&_code]:rounded [&_code]:bg-canvas [&_code]:px-1 [&_code]:font-mono [&_code]:text-[11px] [&_code]:text-sky-300 [&_ul]:list-disc [&_ul]:pl-4">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  components={{
                    p: ({ children }) => <p>{renderNodeChildren(children)}</p>,
                    li: ({ children }) => <li>{renderNodeChildren(children)}</li>,
                    strong: ({ children }) => <strong>{renderNodeChildren(children)}</strong>,
                    em: ({ children }) => <em>{renderNodeChildren(children)}</em>,
                    td: ({ children }) => <td>{renderNodeChildren(children)}</td>,
                  }}
                >
                  {msg.content || (msg.streaming ? 'Thinking...' : '')}
                </ReactMarkdown>
              </div>
            ) : (
              <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-borderSubtle p-3">
        <div className="flex items-end gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
            rows={2}
            placeholder="Ask about impact, auth, request paths, or code..."
            className="flex-1 resize-none rounded-lg border border-borderSubtle bg-canvas px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
          />
          <button
            type="button"
            disabled={sending || !input.trim() || !activeWorkspaceId}
            onClick={() => void handleSend()}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-500 text-white hover:bg-sky-400 disabled:opacity-40"
            title="Send message"
          >
            {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          </button>
        </div>
      </div>
    </aside>
  );
}
