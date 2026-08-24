import styles from "./settings.module.scss";
import { copy } from "@/lib/i18n";
import { resolveServerTenantContext } from "@/lib/data/serverTenantContext";
import { APP_CONFIG } from "@/utils/const.utils";

export default async function SettingsPage() {
  const currentUser = (await resolveServerTenantContext()).user;
  return (
    <div className={styles.page} id="main-content">
      <div className={styles.inner}>
        <p className={styles.eyebrow}>{copy.settings.eyebrow}</p>
        <h1>{copy.settings.title}</h1>
        <p className={styles.lede}>{copy.settings.lede}</p>
        <section className={styles.card}>
          <h2>{copy.settings.account}</h2>
          <dl>
            <div>
              <dt>{copy.settings.name}</dt>
              <dd>{currentUser.display_name}</dd>
            </div>
            <div>
              <dt>{copy.settings.email}</dt>
              <dd>{currentUser.email}</dd>
            </div>
            <div>
              <dt>{copy.settings.status}</dt>
              <dd>{currentUser.status}</dd>
            </div>
          </dl>
        </section>
        <section className={styles.card}>
          <h2>{copy.settings.activeSkills}</h2>
          <ul>
            {copy.agents.map((agent) => (
              <li key={agent.name}>
                <strong>{agent.name}</strong>
                <span>{agent.short}</span>
              </li>
            ))}
          </ul>
        </section>
        <p className={styles.attribution}>{APP_CONFIG.attribution}</p>
      </div>
    </div>
  );
}
