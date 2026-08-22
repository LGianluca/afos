import Link from "next/link";
import { HomeComposer } from "@/lib/components/home/homeComposer/homeComposer";
import {
  HomeTeam,
  PremiumBackground,
} from "@/lib/components/home/homeExperience/homeExperience";
import styles from "./home.module.scss";
import { APP_CONFIG } from "@/utils/const.utils";
import { getAfosRepository } from "@/lib/data";
import { copy } from "@/lib/i18n";

export default async function Home() {
  const chats = await getAfosRepository().listChats();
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
        <HomeComposer />
      </section>
      <section className={styles.demoSection} aria-labelledby="demo-title">
        <div className={styles.sectionHeading}>
          <h2 id="demo-title">{copy.homePage.simulations}</h2>
        </div>
        {chats.length ? <div className={styles.demoGrid}>
          {chats.slice(0, 3).map((chat) => (
            <Link key={chat.id} href={`/chat/${chat.id}`} className={styles.demoCard}>
              <strong>{chat.title}</strong>
              <small>{copy.homePage.demoLabel} · {chat.createdAt}</small>
            </Link>
          ))}
        </div> : <p>Nessuna conversazione persistita è disponibile.</p>}
      </section>
      <HomeTeam />
      <p className={styles.attribution}>{APP_CONFIG.attribution}</p>
    </div>
  );
}
