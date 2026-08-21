"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { MessageComposer } from "@/lib/ui/messageComposer/messageComposer";
import { copy } from "@/lib/i18n";
import styles from "./homeComposer.module.scss";

export function HomeComposer() {
  const router = useRouter();
  const [prefill, setPrefill] = useState("");
  return (
    <div className={styles.composer}>
      <MessageComposer
        key={prefill}
        actionLabel={copy.homePage.startAnalysis}
        id="analysis-request"
        label={copy.homePage.newRequest}
        rows={3}
        prefill={prefill}
        variant="home"
        onSubmit={(text) =>
          router.push(`/chat/demo?request=${encodeURIComponent(text)}`)
        }
      />
      <div className={styles.prompts} aria-label={copy.chat.suggestedRequests}>
        {copy.home.prompts.map((prompt) => (
          <button key={prompt} type="button" onClick={() => setPrefill(prompt)}>
            {prompt}
          </button>
        ))}
      </div>
    </div>
  );
}
