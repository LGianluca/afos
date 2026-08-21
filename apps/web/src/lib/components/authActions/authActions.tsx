"use client";

import { useEffect, useState } from "react";
import { afosApi, AfosHttpError } from "@/lib/api/afosApiClient";
import { authCopy } from "@/lib/i18n/auth.it";
import { useRouter } from "next/navigation";

export function LogoutButton() {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  async function logout() {
    setPending(true);
    try {
      await afosApi.auth.logout();
      router.push("/landing");
      router.refresh();
    } finally {
      setPending(false);
    }
  }
  return (
    <button type="button" onClick={logout} disabled={pending}>
      {pending ? authCopy.working : authCopy.logout}
    </button>
  );
}

/** Validates the HttpOnly session after the server-side cookie presence check. */
export function SessionBootstrap() {
  const router = useRouter();

  useEffect(() => {
    void afosApi.auth.me().catch((error: unknown) => {
      if (error instanceof AfosHttpError && error.status < 500) {
        router.replace("/landing");
        router.refresh();
      }
    });
  }, [router]);

  return null;
}
