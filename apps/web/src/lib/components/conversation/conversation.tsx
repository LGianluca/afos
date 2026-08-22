"use client";

import { useState } from "react";

import type { ArtifactDialogProps, MessagesProps } from "@/types/ui.types";
import { Message } from "@/ui/message/message";
import { ArtifactDialog } from "@/lib/ui/artifactDialog/artifactDialog";

export function Messages({ messages }: MessagesProps) {
  const [artifact, setArtifact] = useState<ArtifactDialogProps | null>(null);

  return (
    <>
      {messages.map((message, index) => (
        <Message
          key={`${message.kind}-${index}`}
          message={message}
          onOpenArtifact={setArtifact}
        />
      ))}

      {artifact ? (
        <ArtifactDialog
          title={artifact.title}
          summary={artifact.summary}
          source="message"
          onClose={() => setArtifact(null)}
        />
      ) : null}
    </>
  );
}
