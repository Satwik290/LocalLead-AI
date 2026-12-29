"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Hero } from "@/components/hero";
import SplitText from "@/components/SplitText";
import { Choice, Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export function AccountForm({ creating }: { creating: boolean }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const demo = useLoad<{ demo: boolean }>("/demo").data?.demo;

  async function viewDemo() {
    setBusy(true);
    try {
      await api("/auth/demo", { method: "POST" });
      router.push("/dashboard");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    const body = Object.fromEntries(new FormData(event.currentTarget));
    try {
      await api(creating ? "/auth/register" : "/auth/login", { method: "POST", body });
      router.push("/dashboard");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto my-auto grid w-full max-w-6xl items-center gap-10 p-6 lg:grid-cols-[1fr_24rem]">
      <Hero />
      <div className="panel grid gap-4">
      {demo ? (
        <>
          <h1 className="text-3xl font-extrabold">LocalLead AI demo</h1>
          <p className="text-sm">Read only. Every business in it is made up.</p>
          <Problem message={error} />
          <Button onClick={viewDemo} disabled={busy}>View demo</Button>
        </>
      ) : (
      <>
      <SplitText
        tag="h1"
        text={creating ? "Create your account" : "Log in to LocalLead AI"}
        className="text-3xl font-extrabold"
        textAlign="left"
        trigger="load"
        splitType="words, chars"
        delay={20}
        duration={0.5}
      />
      <form onSubmit={submit} className="grid gap-3">
        <Field label="Email" name="email" type="email" autoComplete="email" required />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete={creating ? "new-password" : "current-password"}
          minLength={creating ? 12 : undefined}
          maxLength={128}
          required
        />
        {creating && (
          <Choice label="Country" name="country" defaultValue="IN">
            <option value="IN">India</option>
            <option value="US">United States</option>
            <option value="GB">United Kingdom</option>
            <option value="AE">United Arab Emirates</option>
            <option value="AU">Australia</option>
            <option value="CA">Canada</option>
            <option value="SG">Singapore</option>
          </Choice>
        )}
        <Problem message={error} />
        <Button type="submit" disabled={busy}>{creating ? "Create account" : "Log in"}</Button>
      </form>
      <Link className="text-sm underline" href={creating ? "/login" : "/register"}>
        {creating ? "I already have an account" : "Create an account"}
      </Link>
      </>
      )}
      </div>
    </main>
  );
}
