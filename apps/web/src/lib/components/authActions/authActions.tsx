"use client";

import { useState } from "react";
import { afosApi } from "@/lib/api/afosApiClient";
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
