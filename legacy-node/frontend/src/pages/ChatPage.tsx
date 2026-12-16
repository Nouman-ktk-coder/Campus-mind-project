import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { isNotImplemented } from '../api/client';
import { documindApi } from '../api/documind';
import type { Citation } from '../api/types';
import { Icon } from '../components/Icon';

interface Message {
  id: number;
  role: 'user' | 'assistant' | 'system';
  text: string;
  sources?: Citation[];
}

const EXAMPLES = [
  'How many days of annual leave do new employees get?',
  'Which expenses need approval before I spend the money?',
  'What does the contract say about early termination?',
];

/**
 * Answers are shown like a well-referenced page: [1], [2]... in the text become footnote markers, and the
 * passages they point to sit in the margin. Selecting a marker highlights its passage.
 */
export function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [activeMessageId, setActiveMessageId] = useState<number | null>(null);
  const [activeSource, setActiveSource] = useState<number | null>(null);
  const [conversationId, setConversationId] = useState<string | undefined>();
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const sourceRefs = useRef(new Map<number, HTMLLIElement>());

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, busy]);

  const activeMessage = messages.find((m) => m.id === activeMessageId && m.sources?.length);

  function add(message: Omit<Message, 'id'>): number {
    const id = nextId.current++;
    setMessages((current) => [...current, { ...message, id }]);
    return id;
  }

  async function ask(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    add({ role: 'user', text: trimmed });
    setQuestion('');
    setBusy(true);
    try {
      const answer = await documindApi.ask(trimmed, conversationId);
      setConversationId(answer.conversationId); // follow-up questions continue this conversation
      const id = add({ role: 'assistant', text: answer.answer, sources: answer.sources });
      setActiveMessageId(id);
      setActiveSource(null);
    } catch (e) {
      add({
        role: 'system',
        text: isNotImplemented(e)
          ? 'This conversation has expired. Start a new one.'
          : e instanceof Error
            ? e.message
            : 'The question could not be answered.',
      });
    } finally {
      setBusy(false);
    }
  }

  function focusSource(messageId: number, index: number) {
    setActiveMessageId(messageId);
    setActiveSource(index);
    requestAnimationFrame(() =>
      sourceRefs.current.get(index)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }),
    );
  }

  function newConversation() {
    setMessages([]);
    setConversationId(undefined);
    setActiveMessageId(null);
    setActiveSource(null);
    setQuestion('');
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void ask(question);
    }
  }

  return (
    <div className="ask">
      <section className="ask__thread" aria-label="Conversation">
        <div className="thread" data-empty={messages.length === 0 || undefined}>
          {messages.length > 0 && (
            <div className="thread__bar">
              <h2 className="column-title">Conversation</h2>
              <button className="button button--quiet button--small" onClick={newConversation} disabled={busy}>
                New conversation
              </button>
            </div>
          )}
          {messages.length === 0 ? (
            <div className="thread__intro">
              <h1>Ask your documents</h1>
              <p className="lede">
                Every answer is built only from your library and shows the passages it relied on, so you can check it.
              </p>
              <ul className="examples">
                {EXAMPLES.map((example) => (
                  <li key={example}>
                    <button className="example" onClick={() => void ask(example)}>
                      {example}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            messages.map((message) => (
              <article key={message.id} className={`turn turn--${message.role}`}>
                {message.role === 'assistant' ? (
                  <p className="answer">
                    <AnswerText message={message} activeSource={message.id === activeMessageId ? activeSource : null} onCite={focusSource} />
                  </p>
                ) : (
                  <p className="turn__text">{message.text}</p>
                )}
              </article>
            ))
          )}
          {busy && (
            <article className="turn turn--assistant" aria-live="polite">
              <p className="answer answer--pending">Reading the relevant passages…</p>
            </article>
          )}
          <div ref={endRef} />
        </div>

        <form className="composer" onSubmit={submit}>
          <label className="visually-hidden" htmlFor="question">
            Your question
          </label>
          <textarea
            id="question"
            className="composer__input"
            rows={1}
            placeholder="Ask about a policy, contract or manual"
            value={question}
            maxLength={1000}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <button className="composer__send" type="submit" disabled={!question.trim() || busy} aria-label="Ask">
            <Icon name="send" size={18} />
          </button>
        </form>
      </section>

      <aside className="margin" aria-label="Sources">
        <div className="margin__bar">
          <h2 className="column-title">Sources</h2>
        </div>
        {activeMessage?.sources ? (
          <ol className="sources">
            {activeMessage.sources.map((source, index) => (
              <li
                key={`${source.documentId}-${index}`}
                ref={(el) => {
                  if (el) sourceRefs.current.set(index, el);
                  else sourceRefs.current.delete(index);
                }}
                className="source"
                data-active={activeSource === index || undefined}
              >
                <button className="source__button" onClick={() => focusSource(activeMessage.id, index)}>
                  <span className="source__n">{index + 1}</span>
                  <span className="source__body">
                    <span className="source__title">
                      {source.title}
                      {source.page ? <span className="source__page">p. {source.page}</span> : null}
                    </span>
                    <span className="source__excerpt">{source.snippet}</span>
                    {typeof source.score === 'number' && (
                      <span className="source__score">{Math.round(source.score * 100)}% match</span>
                    )}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        ) : (
          <p className="margin__empty">The passages behind an answer appear here. Select a numbered marker to highlight one.</p>
        )}
      </aside>
    </div>
  );
}

/** Turns "...25 days [1] and carry-over [2]." into text with clickable footnote markers. */
function AnswerText({
  message,
  activeSource,
  onCite,
}: {
  message: Message;
  activeSource: number | null;
  onCite: (messageId: number, index: number) => void;
}) {
  const parts = message.text.split(/(\[\d+\])/g);
  return (
    <>
      {parts.map((part, i) => {
        const match = /^\[(\d+)\]$/.exec(part);
        const index = match ? Number(match[1]) - 1 : -1;
        if (!match || !message.sources?.[index]) return <Fragment key={i}>{part}</Fragment>;
        return (
          <button
            key={i}
            className="cite"
            data-active={activeSource === index || undefined}
            onClick={() => onCite(message.id, index)}
            aria-label={`Source ${index + 1}: ${message.sources[index].title}`}
          >
            {index + 1}
          </button>
        );
      })}
    </>
  );
}
