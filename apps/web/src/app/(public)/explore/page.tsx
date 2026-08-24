import Link from "next/link";
import styles from "./explore.module.scss";
import { APP_CONFIG, EXPLORE } from "@/utils/const.utils";
import { copy } from "@/lib/i18n";
import { AgentOrgChart } from "@/components/agents/agentOrgChart/agentOrgChart";


function Brand() {
  return (
    <Link href="/" className={styles.brand}>
      <span>{APP_CONFIG.name.slice(0, 2)}</span>{APP_CONFIG.name.slice(2)} <small>by {APP_CONFIG.company}</small>
    </Link>
  );
}

export default function ExplorePage() {
  return (
    <main className={styles.landingDiscoverParity}>
      <header>
        <Brand />
        <Link href="/landing">{copy.landing.accessWorkspace}</Link>
      </header>
      <section>
        <p className={styles.eyebrow}>{EXPLORE.eyebrow}</p>
        <h1>
          {EXPLORE.title}
        </h1>
        <p>{EXPLORE.subtitle}</p>
        <AgentOrgChart />
        <Link className={styles.landingParityPrimary} href="/landing">
          {copy.landing.accessWorkspace}
        </Link>
      </section>
    </main>
  );
}
