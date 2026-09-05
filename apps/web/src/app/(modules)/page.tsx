import Link from "next/link";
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
        <Link href="/conversations/new">Nuova conversazione</Link>
        <p>Conversazioni salvate nel progetto. Le risposte generali non costituiscono una valutazione di ammissibilità.</p>
      </section>
      <HomeTeam />
      <p className={styles.attribution}>{APP_CONFIG.attribution}</p>
    </div>
  );
}
