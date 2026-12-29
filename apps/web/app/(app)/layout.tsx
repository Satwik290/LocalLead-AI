"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Motion } from "@/components/motion";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

const PAGES = ["Dashboard", "Services", "Campaigns", "Leads", "Board", "Drafts", "Quality"];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const { data: me } = useLoad<Schema<"Session_">>("/users/me");

  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const row = menu.current;
    const here = row?.querySelector<HTMLElement>("[aria-current]");
    if (row && here) row.scrollLeft = here.offsetLeft - (row.clientWidth - here.clientWidth) / 2;
  }, [path, me]);

  async function logOut() {
    await api("/auth/logout", { method: "POST" });
    router.push("/login");
  }

  if (!me) return <p className="p-6">Loading…</p>;
  return (
    <>
      <header className="pt-2">
        <nav className="topnav">
          <span className="brand">LocalLead AI</span>
          <div ref={menu} className="menu">
            {PAGES.map((page) => {
              const href = `/${page.toLowerCase()}`;
              const here = path.startsWith(href);
              return (
                <Link key={page} href={href} aria-current={here ? "page" : undefined}>
                  {page}
                </Link>
              );
            })}
          </div>
          <Button variant="ghost" size="sm" className="out" onClick={logOut}>
            Log out
          </Button>
        </nav>
      </header>
      <Motion key={path} className="mx-auto grid w-full max-w-6xl gap-8 p-4">
        {children}
      </Motion>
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
