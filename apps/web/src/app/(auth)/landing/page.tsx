"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { AgentOrgChart } from "@/lib/components/agents/agentOrgChart/agentOrgChart";
import { afosApi, AfosHttpError } from "@/lib/api/afosApiClient";
import { APP_CONFIG, EXPLORE } from "@/utils/const.utils";
import { copy } from "@/lib/i18n";
import { useRouter } from "next/navigation";
import { authCopy } from "@/lib/i18n/auth.it";
import styles from "./landing.module.scss";

type Mode = "access" | "register" | "discover";

function Brand() {
  return (
    <Link href="/landing" className={styles["landing-parity-brand"]}>
      <span>{APP_CONFIG.name.slice(0, 2)}</span>{APP_CONFIG.name.slice(2)} <small>by {APP_CONFIG.company}</small>
    </Link>
  );
}

export default function LandingPage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("access");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "");
    const password = String(form.get("password") ?? "");
    setPending(true);
    setNotice("");
    try {
      if (mode === "register") {
        await afosApi.auth.register({
          email,
          password,
          display_name: String(form.get("displayName") ?? ""),
        });
        setMode("access");
        setNotice(authCopy.registrationSuccess);
      } else {
        await afosApi.auth.login({ email, password });
        router.push("/");
        router.refresh();
      }
    } catch (error) {
      setNotice(
        error instanceof AfosHttpError && error.status === 503
          ? authCopy.apiUnavailable
          : authCopy.authFailed,
      );
    } finally {
      setPending(false);
    }
  }

  async function requestPasswordReset() {
    const email = document.querySelector<HTMLInputElement>("#email")?.value;
    if (!email) return setNotice(authCopy.emailRequired);
    setPending(true);
    try {
      await afosApi.auth.requestPasswordReset({ email });
      setNotice(authCopy.passwordResetRequested);
    } catch {
      setNotice(authCopy.authFailed);
    } finally {
      setPending(false);
    }
  }

  if (mode === "discover") {
    return (
      <main className={styles["landing-discover-parity"]}>
        <header><Brand /><button type="button" onClick={() => setMode("access")}>{copy.landing.signIn}</button></header>
        <section>
          <p className={styles.eyebrow}>{copy.landing.eyebrow}</p>
          <h1>{copy.landing.titlePrefix} <em>{copy.landing.titleEmphasis}</em><br />{copy.landing.titleSuffix}</h1>
          <p>{EXPLORE.subtitle}</p>
          <AgentOrgChart />
          <button className={styles["landing-parity-primary"]} type="button" onClick={() => setMode("access")}>{copy.landing.accessDemo}</button>
        </section>
      </main>
    );
  }

  return (
    <main className={styles["landing-auth-page"]}>
      <div className={styles["landing-auth-shell"]}>
        <section className={styles["landing-auth-hero"]}>
          <Brand />
          <div className={styles["landing-auth-copy"]}>
            <p className={styles["landing-microcopy"]}>{copy.landing.eyebrow}</p>
            <h1>{copy.landing.titlePrefix} <em>{copy.landing.titleEmphasis}</em><br />{copy.landing.titleSuffixFirst}<br />{copy.landing.titleSuffixLast}</h1>
            <p>{EXPLORE.subtitle}</p>
            <div className={styles["landing-auth-ctas"]}>
              <button type="button" onClick={() => setMode("discover")}>{copy.landing.discover}</button>
              <button className={styles.active} type="button" onClick={() => setMode("access")}>{copy.landing.signIn}</button>
            </div>
          </div>
          <footer><div>{copy.landing.pillars.map((pillar) => <span key={pillar}>{pillar}</span>)}</div><small>{APP_CONFIG.attribution}</small></footer>
        </section>
        <section className={styles["landing-login-panel"]}>
          <div>
            <p className={styles["landing-microcopy"]}>{copy.landing.workspaceAccess}</p>
            <h2>{copy.landing.welcome}</h2>
            <p>{copy.landing.loginLede}</p>
          </div>
          <div className={styles["landing-login-tabs"]} role="group" aria-label={copy.landing.accountMode}>
            <button className={mode === "access" ? styles.active : ""} type="button" onClick={() => setMode("access")}>{copy.landing.signIn}</button>
            <button className={mode === "register" ? styles.active : ""} type="button" onClick={() => setMode("register")}>{copy.landing.createAccount}</button>
          </div>
          <form onSubmit={handleSubmit}>
            {mode === "register" ? <><label htmlFor="displayName">{authCopy.displayName}</label><input id="displayName" name="displayName" type="text" autoComplete="name" required /></> : null}
            <label htmlFor="email">{copy.landing.email}</label>
            <input id="email" name="email" type="email" autoComplete="email" placeholder={copy.landing.emailPlaceholder} required />
            <label htmlFor="password">{copy.landing.password}</label>
            <input id="password" name="password" type="password" autoComplete={mode === "register" ? "new-password" : "current-password"} minLength={mode === "register" ? 12 : 1} placeholder={copy.landing.passwordPlaceholder} required />
            {mode === "access" ? <div className={styles["landing-login-row"]}>
              <button type="button" onClick={requestPasswordReset} disabled={pending}>{copy.landing.forgotPassword}</button>
            </div> : null}
            <button className={styles["landing-parity-primary"]} type="submit" disabled={pending}>{pending ? authCopy.working : mode === "register" ? copy.landing.createAccount : copy.landing.signIn}</button>
          </form>
          {notice ? <p className={styles["landing-login-notice"]} role="status">{notice}</p> : null}
          <small>{authCopy.authNotice}</small>
        </section>
      </div>
    </main>
  );
}
