import type { TenantContext } from "@/lib/data/tenantContext";

export function TenantOnboarding({ tenant }: { tenant: TenantContext }) {
  const noOrganization = tenant.kind === "no-organization";
  return (
    <section aria-labelledby="tenant-onboarding-title">
      <p>{noOrganization ? "Organizzazione richiesta" : "Workspace richiesto"}</p>
      <h1 id="tenant-onboarding-title">
        {noOrganization
          ? "Non hai ancora un'organizzazione attiva."
          : "L'organizzazione selezionata non ha ancora un workspace attivo."}
      </h1>
      <p>
        {noOrganization
          ? "Crea o ottieni accesso a un'organizzazione per iniziare."
          : "Crea o ottieni accesso a un workspace per iniziare."}
      </p>
    </section>
  );
}
