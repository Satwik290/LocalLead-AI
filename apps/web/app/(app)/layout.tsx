"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

const PAGES = ["Dashboard", "Services", "Campaigns", "Leads", "Board", "Drafts", "Quality"];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const { data: me } = useLoad<Schema<"Session_">>("/users/me");

  async function logOut() {
    await api("/auth/logout", { method: "POST" });
    router.push("/login");
  }

  if (!me) return <p className="p-6">Loading…</p>;
  return (
    <>
      <header className="border-b bg-[var(--deep)] text-white">
        <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 px-4">
          <span className="mr-3 py-3 text-lg font-black">LocalLead AI</span>
          {PAGES.map((page) => {
            const href = `/${page.toLowerCase()}`;
            const here = path.startsWith(href);
            return (
              <Link
                key={page}
                href={href}
                aria-current={here ? "page" : undefined}
                className={`border-b-4 py-3 hover:border-white/50 focus-visible:outline-white ${here ? "border-[var(--signal)] font-bold" : "border-transparent"}`}
              >
                {page}
              </Link>
            );
          })}
          <Button variant="ghost" size="sm" className="ml-auto text-white hover:bg-white/15 hover:text-white" onClick={logOut}>
            Log out
          </Button>
        </nav>
      </header>
      <main className="mx-auto grid w-full max-w-6xl gap-6 p-4">{children}</main>
      <footer className="mx-auto max-w-6xl p-4 text-xs text-muted-foreground">
        Some business data ©{" "}
        <a className="underline" href="https://www.openstreetmap.org/copyright">
          OpenStreetMap contributors
        </a>{" "}
        (ODbL)
      </footer>
    </>
  );
}
