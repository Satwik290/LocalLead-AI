"use client";

import Link from "next/link";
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

  async function logOut() {
    await api("/auth/logout", { method: "POST" });
    router.push("/login");
  }

  if (!me) return <p className="p-6">Loading…</p>;
  return (
    <>
      <header className="pt-2">
        <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-1 gap-y-1 px-4">
          <span className="brand mr-3 py-2">LocalLead AI</span>
          {PAGES.map((page) => {
            const href = `/${page.toLowerCase()}`;
            const here = path.startsWith(href);
            return (
              <Link
                key={page}
                href={href}
                aria-current={here ? "page" : undefined}
                className={`rounded-full px-3 py-1 font-semibold ${here ? "bg-foreground text-background" : "hover:bg-muted"}`}
              >
                {page}
              </Link>
            );
          })}
          <Button variant="ghost" size="sm" className="ml-auto" onClick={logOut}>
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
