"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { data: me } = useLoad<Schema<"Session_">>("/users/me");

  async function logOut() {
    await api("/auth/logout", { method: "POST" });
    router.push("/login");
  }

  if (!me) return <p className="p-6">Loading…</p>;
  return (
    <>
      <header className="border-b">
        <nav className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-4 gap-y-2 p-3 text-sm">
          <span className="font-semibold">LocalLead AI</span>
          <Link href="/dashboard">Dashboard</Link>
          <Link href="/services">Services</Link>
          <Link href="/campaigns">Campaigns</Link>
          <Link href="/leads">Leads</Link>
          <Link href="/board">Board</Link>
          <Link href="/drafts">Drafts</Link>
          <Link href="/quality">Quality</Link>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={logOut}>
            Log out
          </Button>
        </nav>
      </header>
      <main className="mx-auto grid w-full max-w-5xl gap-6 p-4">{children}</main>
      <footer className="mx-auto max-w-5xl p-4 text-xs text-muted-foreground">
        Some business data ©{" "}
        <a className="underline" href="https://www.openstreetmap.org/copyright">
          OpenStreetMap contributors
        </a>{" "}
        (ODbL)
      </footer>
    </>
  );
}
