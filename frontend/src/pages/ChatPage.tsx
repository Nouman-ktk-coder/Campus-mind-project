import { useEffect, useRef, useState, type FormEvent } from 'react';
import { isNotImplemented } from '../api/client';
import { documindApi } from '../api/documind';
import type { Citation } from '../api/types';

interface Message {
  id: number;
  role: 'user' | 'assistant' | 'system';
  text: string;
  sources?: Citation[];
}

const EXAMPLES = ['How many leave days do employees get?', 'Summarise the refund policy', 'Who approves expenses?'];

export function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, busy]);

  const add = (message: Omit<Message, 'id'>) =>
    setMessages((current) => [...current, { ...message, id: nextId.current++ }]);

  async function ask(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    add({ role: 'user', text: trimmed });
    setQuestion('');
    setBusy(true);
    try {
      const answer = await documindApi.ask(trimmed);
      add({ role: 'assistant', text: answer.answer, sources: answer.sources });
    } catch (e) {
      add({
        role: 'system',
        text: isNotImplemented(e)
          ? 'The chat API arrives in step 5 (retrieve relevant chunks, then answer with citations).'
          : e instanceof Error
            ? e.message
            : 'Something went wrong',
      });
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  return (
    <section className="page page--chat">
      <header className="page__header">
        <div>
          <h1>Ask your documents</h1>
          <p className="muted">Answers come only from your uploaded documents, with the sources they used.</p>
        </div>
      </header>

      <div className="chat card">
        <div className="chat__messages">
          {messages.length === 0 && (
            <div className="chat__empty">
              <p className="muted">Try a question like:</p>
              <div className="chips">
                {EXAMPLES.map((example) => (
                  <button key={example} className="chip" onClick={() => void ask(example)}>
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message) => (
            <div key={message.id} className={`message message--${message.role}`}>
              <div className="message__bubble">{message.text}</div>
              {message.sources && message.sources.length > 0 && (
                <ol className="sources">
                  {message.sources.map((source, index) => (
                    <li key={`${source.documentId}-${index}`}>
                      <span className="strong">
                        [{index + 1}] {source.title}
                        {source.page ? `, p. ${source.page}` : ''}
                      </span>
                      <span className="muted small"> {source.snippet}</span>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          ))}
          {busy && <div className="message message--assistant"><div className="message__bubble typing">Thinking…</div></div>}
          <div ref={endRef} />
        </div>

        <form className="chat__input" onSubmit={submit}>
          <input
            className="input"
            placeholder="Ask a question about your documents…"
            value={question}
            maxLength={1000}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button className="button" type="submit" disabled={!question.trim() || busy}>
            Ask
          </button>
        </form>
      </div>
    </section>
  );
}
