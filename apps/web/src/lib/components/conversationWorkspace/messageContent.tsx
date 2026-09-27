"use client";

import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Match the report reader's external-link policy; never turn credentials into links. */
export function safeExternalHref(value: string | undefined): string | undefined {
  if (!value || /[\u0000-\u0020\u007f]/.test(value)) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : undefined;
  } catch {
    return undefined;
  }
}

/** Only display persisted text. HTML and remote images cannot create active content. */
export function MessageContent({ content, className, tableClassName }: {
  content: string;
  className?: string;
  tableClassName?: string;
}) {
  return <div className={className}>
    <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
      a: ({ href, children }) => {
        const safeHref = safeExternalHref(href);
        return safeHref
          ? <a href={safeHref} target="_blank" rel="noopener noreferrer">{children}</a>
          : <span>{children}</span>;
      },
      img: ({ alt }) => <span>{alt ? `[Immagine: ${alt}]` : "[Immagine]"}</span>,
      table: ({ children }) => <div className={tableClassName} role="region"
        aria-label="Tabella nella risposta" tabIndex={0}><table>{children}</table></div>,
      th: ({ children, style }) => <th scope="col" style={style}>{children}</th>,
      // Messages are sections within the conversation, not new page titles.
      h1: ({ children }) => <h3>{children}</h3>,
      h2: ({ children }) => <h3>{children}</h3>,
      h3: ({ children }) => <h4>{children}</h4>,
    }}>{content}</Markdown>
  </div>;
}
