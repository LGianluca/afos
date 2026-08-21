"use client";

import { useEffect, useRef, useState } from "react";
import { Messages } from "@/lib/components/conversation/conversation";
import { MessageComposer } from "@/lib/ui/messageComposer/messageComposer";
import { APP_CONFIG } from "@/utils/const.utils";
import { copy } from "@/lib/i18n";
import { preEligibilityOutcomeToMessages } from "@/lib/adapters/preEligibility.adapter";
import { getAfosRepository } from "@/lib/data";
import styles from "./chatWorkspace.module.scss";
import ChatHeader from "@/lib/ui/chatHeader/chatHeader";
import { ChatWorkspaceProps, MessageProps } from "@/lib/types/ui.types";

const workspaceClass = `${styles.workspace} grid relative w-100 h-100 o-hidden`;
const bodyClass = `${styles.body} relative w-100`;
const emptyClass = `${styles.empty} relative o-hidden`;
const eyebrowClass = `${styles.eyebrow} uppercase`;
const promptsClass = `${styles.prompts} flex f-wrap g-3`;
const composerDockClass = `${styles.composerDock} relative w-100`;

export function ChatWorkspace({
  title,
  subtitle,
  intro,
  prompts,
  chat,
  project,
}: ChatWorkspaceProps) {
  const [conversation, setConversation] = useState(chat?.conversation ?? []);
  const [prefill, setPrefill] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const hasConversation = conversation.length > 0;

  useEffect(() => {
    endRef.current?.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "end",
    });
  }, [conversation.length]);

  async function addDemoResponse(text: string) {
    const outcome = await getAfosRepository().evaluatePreEligibility(text);
    const response: MessageProps[] = [
      { kind: "text", text: copy.preEligibility.received },
      ...preEligibilityOutcomeToMessages(outcome),
    ];
    setConversation((current) => [
      ...current,
      { role: "user", messages: [{ kind: "text", text }] },
      { role: "afos", messages: response },
    ]);
  }

  return (
    <div className={workspaceClass} id="main-content">
      <ChatHeader title={title} subtitle={subtitle} project={project} />
      <section
        className={bodyClass}
        aria-label={copy.chat.conversation}
        aria-live="polite"
      >
        {hasConversation ? (
          conversation.map((conversationEntry, index) => (
            <article
              className={`${styles.message} ${conversationEntry.role === "afos" ? `${styles.messageAfos} w-100` : styles.messageUser}`}
              key={`${conversationEntry.role}-${index}`}
            >
              <p
                className={`${styles.messageAuthor} uppercase ${conversationEntry.role === "afos" ? "flex a-center" : ""}`}
              >
                {conversationEntry.role === "afos"
                  ? APP_CONFIG.name
                  : copy.chat.user}
              </p>
              <Messages messages={conversationEntry.messages} />
            </article>
          ))
        ) : (
          <section className={emptyClass}>
            <p className={eyebrowClass}>{copy.chat.flow}</p>
            <h2>{intro}</h2>
            {prompts.length ? (
              <div
                className={promptsClass}
                aria-label={copy.chat.suggestedRequests}
              >
                {prompts.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => setPrefill(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            ) : null}
          </section>
        )}
        <div ref={endRef} />
      </section>
      <footer className={composerDockClass}>
        <MessageComposer
          key={prefill}
          actionLabel={copy.chat.send}
          id="chat-request"
          label={copy.chat.message}
          prefill={prefill}
          onSubmit={addDemoResponse}
        />
      </footer>
    </div>
  );
}
