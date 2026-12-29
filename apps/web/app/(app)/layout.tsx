"use client";

import Link from "next/link";
import { useRef } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Motion } from "@/components/motion";
import { api, type Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

// The bottom bar on a phone shows these; the rest sit under More.
const MAIN = ["Dashboard", "Campaigns", "Leads", "Board", "Drafts"];
const REST = ["Services", "Quality"];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const { data: me } = useLoad<Schema<"Session_">>("/users/me");

  const demo = useLoad<{ demo: boolean }>("/demo").data?.demo;

  const more = useRef<HTMLDivElement>(null);

  async function logOut() {
    await api("/auth/logout", { method: "POST" });
    router.push("/login");
  }

  if (!me) return <p className="p-6">Loading…</p>;
  const link = (page: string) => {
    const href = `/${page.toLowerCase()}`;
    return (
      <Link
        key={page}
        href={href}
        aria-current={path.startsWith(href) ? "page" : undefined}
        onClick={() => more.current?.matches(":popover-open") && more.current.hidePopover()}
      >
        {page}
      </Link>
    );
  };

  return (
    <div className="shell">
      <nav className="rail">
        <span className="brand">LocalLead AI</span>
        <div className="tabs">
          {MAIN.map(link)}
          <button type="button" className="more-button" popoverTarget="more">
            More
          </button>
          <div id="more" ref={more} popover="auto" className="more">
            {REST.map(link)}
            <button type="button" className="out" onClick={logOut}>
              Log out
            </button>
          </div>
        </div>
      </nav>
      <div className="min-w-0">
        {demo && (
          <p role="status" className="mx-auto max-w-6xl p-4 pb-0 text-sm font-bold md:px-8">
            Read-only demo. Every business here is made up, and the AI answers are scripted.
          </p>
        )}
        <Motion key={path} className="mx-auto grid w-full max-w-6xl gap-8 p-4 md:p-8">
          {children}
        </Motion>
        <footer className="mx-auto max-w-6xl p-4 text-xs text-muted-foreground md:px-8">
          Some business data ©{" "}
          <a className="underline" href="https://www.openstreetmap.org/copyright">
            OpenStreetMap contributors
          </a>{" "}
          (ODbL)
        </footer>
      </div>
    </div>
  );
}
