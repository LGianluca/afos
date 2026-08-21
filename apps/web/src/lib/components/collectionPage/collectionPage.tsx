import Link from "next/link";
import styles from "./collectionPage.module.scss";
import type { CollectionPageProps } from "@/lib/types/ui.types";

const pageClass = styles.page;
const innerClass = `${styles.inner} relative w-100`;
const eyebrowClass = styles.eyebrow;
const ledeClass = styles.lede;
const gridClass = `${styles.grid} grid list-none p-0`;
const cardClass = `${styles.card} flex f-column relative o-hidden`;
const cardHeadClass = "flex a-start j-between g-4";
const statusClass = styles.status;

export function CollectionPage({
  eyebrow,
  title,
  lede,
  items,
  empty,
}: CollectionPageProps) {
  return (
    <div className={pageClass} id="main-content">
      <div className={innerClass}>
        <p className={eyebrowClass}>{eyebrow}</p>
        <h1>{title}</h1>
        <p className={ledeClass}>{lede}</p>
        {items.length ? (
          <ul className={gridClass}>
            {items.map((item) => (
              <li key={item.id}>
                <Link href={item.href} className={cardClass}>
                  <div className={cardHeadClass}>
                    <h2>{item.title}</h2>
                    {item.label ? (
                      <span className={statusClass}>{item.label}</span>
                    ) : null}
                  </div>
                  <p>{item.description}</p>
                  {item.detail ? <strong>{item.detail}</strong> : null}
                  {item.metadata ? <small>{item.metadata}</small> : null}
                </Link>
              </li>
            ))}
          </ul>
        ) : empty ? (
          <section className={styles.empty} aria-live="polite">
            <h2>{empty.title}</h2>
            <p>{empty.description}</p>
          </section>
        ) : null}
      </div>
    </div>
  );
}
