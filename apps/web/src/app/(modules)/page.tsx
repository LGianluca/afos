import {
  HomeTeam,
  PremiumBackground,
} from "@/lib/components/home/homeExperience/homeExperience";
import styles from "./home.module.scss";
import { APP_CONFIG } from "@/utils/const.utils";
import { copy } from "@/lib/i18n";

export default function Home() {
  return (
    <div className={styles.page}>
      <PremiumBackground />
      <section className={styles.hero} aria-labelledby="home-title">
        <p className={styles.eyebrow}>
          <span aria-hidden="true" /> {copy.homePage.eyebrow}
        </p>
        <h1 id="home-title">{copy.homePage.title}</h1>
        <p className={styles.lede}>
          {copy.homePage.lede}
          <br />
          {copy.homePage.ledeDetail}
        </p>
        <div role="status">
          <p>Conversazioni non disponibili: il backend non espone ancora questa funzionalità.</p>
          <p>
            Valutazione governed non disponibile: sarà attivata solo dopo un endpoint
            tenant-scoped che costruisca ed esegua server-side lo snapshot autoritativo.
          </p>
        </div>
      </section>
      <HomeTeam />
      <p className={styles.attribution}>{APP_CONFIG.attribution}</p>
    </div>
  );
}
